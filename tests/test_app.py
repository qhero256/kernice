# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""What can be proved without touching the PC: everything happens in a temporary folder. Windows, Linux and macOS.
python -m unittest discover -s tests"""
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

TMP = Path(os.path.realpath(tempfile.mkdtemp(prefix="kernice-")))
os.environ["KERNICE_STATE"] = str(TMP / "state")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
import auto  # noqa: E402
import clean  # noqa: E402
import codes  # noqa: E402
import core  # noqa: E402
import drivers  # noqa: E402
import games  # noqa: E402
import machine  # noqa: E402
import memory  # noqa: E402
import parcels  # noqa: E402
import remove  # noqa: E402
import repair  # noqa: E402
import startup  # noqa: E402
import tweaks  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
QUIET = core.Ctx(lambda e: None)


def link(at, to):
    """A door to another folder: a link, or a junction in Windows."""
    if core.WIN:
        subprocess.run(["cmd", "/c", "mklink", "/J", str(at), str(to)], check=True, stdout=subprocess.DEVNULL)
    else:
        os.symlink(to, at)


def put(path, text="x", days=0):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    if days:
        t = time.time() - days * 86400
        os.utime(path, (t, t))
    return path


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


class Files(unittest.TestCase):
    def test_wipe_never_follows_a_link(self):
        outside, box = TMP / "w/outside", TMP / "w/box"
        keep = put(outside / "document.txt", "mine", 9)
        put(box / "a/old.tmp", "1234", 9)
        put(box / "new.tmp")
        link(box / "door", outside)
        link(box / "a/door", outside)
        self.assertEqual(clean.wipe(box, True, 86400), 4)
        self.assertEqual(keep.read_text(), "mine")
        self.assertTrue((box / "new.tmp").exists())
        self.assertFalse((box / "a/old.tmp").exists())
        link(TMP / "w/top", outside)
        self.assertEqual(clean.wipe(TMP / "w/top"), 0)
        self.assertTrue(keep.exists())

    def test_size_does_not_follow(self):
        put(TMP / "s/real/a", "12345")
        put(TMP / "s/big/b", "1" * 5000)
        link(TMP / "s/real/door", TMP / "s/big")
        self.assertLess(core.size_of(TMP / "s/real"), 5000)

    def test_save_is_whole(self):
        f = TMP / "j/x.json"
        core.save(f, {"ñ": 1})
        self.assertEqual(core.load(f, {}), {"ñ": 1})
        self.assertEqual([p.name for p in f.parent.iterdir()], ["x.json"])
        f.write_text("{half")
        self.assertEqual(core.load(f, {}), {})


class Undo(unittest.TestCase):
    def setUp(self):
        self.j = core.journal()
        core.save(self.j.path, [])

    def test_file_goes_back(self):
        f = put(TMP / "u/conf", "old\r\ntext")
        old = f.read_bytes()
        core.set_file("t", f, "new")
        core.set_file("t", f, "newer")
        core.set_file("t", TMP / "u/other", "made by us")
        self.assertEqual(len(self.j.all()), 2)
        done, failed = self.j.undo()
        self.assertEqual((len(done), failed, f.read_bytes()), (2, [], old))
        self.assertFalse((TMP / "u/other").exists())
        self.assertEqual(self.j.all(), [])

    def test_the_folders_made_for_a_file_go_too(self):
        first = TMP / "u/new"
        core.set_file("t", first / "a/one", "x")
        core.set_file("t", first / "a/two", "x")
        self.assertEqual(self.j.undo()[1], [])
        self.assertEqual((first.exists(), first.parent.exists()), (False, True))
        core.set_file("t", first / "a/one", "x")
        put(first / "mine")
        self.j.undo()
        self.assertEqual([p.name for p in first.iterdir()], ["mine"])       # what somebody else put there stays, and its folder too

    def test_what_fails_stays_written(self):
        self.j.add("bad", "cmd", {"at": "x", "back": [sys.executable, "-c", "raise SystemExit(3)"]})
        self.j.add("good", "none", {"at": "y"})
        done, failed = self.j.undo()
        self.assertEqual((done, [f["key"] for f in failed], [r["key"] for r in self.j.all()]), (["good"], ["bad"], ["bad"]))

    def test_broken_journal_stops_changes(self):
        self.j.path.write_text("[{broken")
        with self.assertRaises(core.Refused):
            self.j.add("a", "none", {"at": "1"})
        self.assertEqual(self.j.path.read_text(), "[{broken")

    def test_everything_written_can_be_undone(self):
        kinds = set()
        for f in (ROOT / "app").glob("*.py"):
            kinds |= set(re.findall(r'\.add\([^,\n]+(?:\([^)]*\))?, "(\w+)", \{"at"', f.read_text("utf-8")))
        self.assertGreater(len(kinds), 5)
        known = {k for f in (ROOT / "app").glob("*.py") for k in re.findall(r'@(?:core\.)?undoes\("(\w+)"\)', f.read_text("utf-8"))}
        self.assertEqual(kinds - known, set())

    def test_the_map_of_modules_is_the_real_one(self):
        """An action or a way back that is not in the map of core.py would not be found: it is loaded only when it is asked for."""
        for name, here in (("action", core.ACTIONS_IN), ("undoes", core.UNDO_IN)):
            real = {k: f.stem for f in (ROOT / "app").glob("*.py") for k in re.findall(rf'^@(?:core\.)?{name}\("(\w+)"', f.read_text("utf-8"), re.M)}
            real = {k: m for k, m in real.items() if m != "core"}
            self.assertEqual({k: here.get(k) for k in real}, real)
            self.assertEqual({k for k in here if k not in real and (ROOT / "app" / f"{here[k]}.py").exists()}, set())

    def test_two_at_once(self):
        code = ("import sys;sys.path.insert(0,sys.argv[1])\nimport core\n"
                "for i in range(25): core.journal().add('k','none',{'at':sys.argv[2]+str(i)})")
        all_ = [subprocess.Popen([sys.executable, "-c", code, str(ROOT / "app"), n]) for n in "abc"]
        self.assertEqual([p.wait() for p in all_], [0, 0, 0])
        self.assertEqual(len(self.j.all()), 75)

    def test_restore_takes_the_guards_and_the_hour_too(self):
        import power
        import shield
        folder = TMP / "documents"
        folder.mkdir(exist_ok=True)
        was, shield._folders = shield._folders, lambda: [folder]
        self.addCleanup(setattr, shield, "_folders", was)
        shield._decoys(QUIET, {"on": True})
        self.assertEqual(len(list(folder.iterdir())), 1)
        core.save(power.STATE, {"token": "1", "what": "off", "when": {"in": 5}, "awake": 0})
        auto._restore_user(QUIET, {})
        self.assertEqual((list(folder.iterdir()), power.STATE.exists()), ([], False))

    def test_restore_leaves_nothing(self):
        f = put(TMP / "r/conf", "before")
        core.set_file("t", f, "after")
        self.assertEqual(auto._restore(QUIET, {})["undone"], 1)
        self.assertEqual(f.read_text(), "before")


@unittest.skipUnless(core.WIN, "only Windows has a registry")
class Registry(unittest.TestCase):
    TOP = r"HKCU\Software\KerniceTest"

    def setUp(self):
        import win
        self.win = win
        win.drop_tree(self.TOP)
        core.save(core.USER / "undo.json", [])
        core.save(core.STATE / "undo.json", [])
        self.addCleanup(win.drop_tree, self.TOP)

    def test_the_folders_that_were_made_go_too(self):
        """In any order: the last change that is undone takes out what was made to write there, and nothing else."""
        for order in (1, -1):
            self.win.put(self.TOP, "hers", 1, 4)
            for name in ("one", "two"):
                self.win.set_reg(name, self.TOP + r"\a\b", name, 1)
            self.assertEqual(self.win.values(self.TOP + r"\a\b"), {"one": 1, "two": 1})
            for r in core.journal().all()[::order]:
                self.assertEqual(core.journal().undo(ids=[r["id"]])[1], [])
            self.assertEqual((self.win.subkeys(self.TOP), self.win.values(self.TOP)), ([], {"hers": 1}))

    def test_what_somebody_else_wrote_there_stays(self):
        self.win.set_reg("one", self.TOP + r"\a\b", "one", 1)
        self.win.put(self.TOP + r"\a", "theirs", 1, 4)
        core.journal().undo()
        self.assertEqual((self.win.subkeys(self.TOP + r"\a"), self.win.values(self.TOP + r"\a")), ([], {"theirs": 1}))


class Quarantine(unittest.TestCase):
    def setUp(self):
        self.home = TMP / "home"
        shutil.rmtree(self.home, ignore_errors=True)
        self.base = self.home / ("AppData/Roaming" if core.WIN else "Library/Application Support" if core.MAC else ".config")
        self.base.mkdir(parents=True)
        self.was = remove.who, core.LOCAL if core.WIN else None, core.ROAMING if core.WIN else None
        remove.who = lambda: (os.getuid() if hasattr(os, "getuid") else 0, 0, self.home)
        if core.WIN:
            core.LOCAL, core.ROAMING = self.home / "AppData/Local", self.base
            core.LOCAL.mkdir(parents=True)
        self.app = {"id": "x:zorro", "name": "Zorro Player 3.2", "maker": "Zorro Inc", "dir": "", "side": "user"}
        core.save(core.journal().path, [])

    def tearDown(self):
        remove.who = self.was[0]
        if core.WIN:
            core.LOCAL, core.ROAMING = self.was[1:]

    def test_round_trip(self):
        put(self.base / "Zorro Player/settings.ini", "vol=3")
        put(self.base / "Other/keep.ini")
        put(self.base / "Zorro Player Pro Studio/x")
        found = [x for x in remove.leftovers(self.app, []) if x["kind"] == "file" and x["at"].startswith(str(self.home))]
        self.assertEqual([os.path.basename(x["at"]) for x in found if x["sure"]], ["Zorro Player"])
        n, _, failed = remove.quarantine("Zorro", [x for x in found if x["sure"]], "user")
        self.assertEqual((n, failed), (1, []))
        self.assertFalse((self.base / "Zorro Player").exists())
        self.assertTrue((self.base / "Other/keep.ini").exists())
        _, failed = core.journal().undo("remove")
        self.assertEqual(failed, [])
        self.assertEqual((self.base / "Zorro Player/settings.ini").read_text(), "vol=3")

    def test_passwords_are_not_chosen(self):
        put(self.base / "Zorro Player/Default/Login Data")
        found = [x for x in remove.leftovers(self.app, []) if x["at"].startswith(str(self.home))]
        self.assertEqual([(x["sure"], x["own"]) for x in found], [(False, True)])

    def test_places_never_taken(self):
        put(self.home / "Documents/Zorro Player/novel.txt")
        put(self.home / "Desktop/Zorro Player/novel.txt")
        link(self.base / "door", self.home / "Documents")
        for p in (self.home, self.home / "Documents", self.home / "Documents/Zorro Player", self.home / "Desktop/Zorro Player", self.base, self.base / "door/Zorro Player",
                  self.base / "../../Documents", self.base / "Microsoft", Path(os.sep), Path(os.sep, "etc"), core.STATE, core.USER, Path(sys.executable)):
            for side in ("user", "root"):
                self.assertFalse(remove.may_take(p, side), f"{side} {p}")
        n, _, failed = remove.quarantine("x", [{"kind": "file", "at": str(self.home / "Documents")}], "user")
        self.assertEqual((n, len(failed)), (0, 1))
        self.assertEqual(core.journal().all(), [])

    def test_expires(self):
        put(self.base / "Zorro Player/a")
        remove.quarantine("Zorro", [{"kind": "file", "at": str(self.base / "Zorro Player")}], "user")
        remove.expire()
        self.assertEqual(len(core.journal().all()), 1)
        core.save(core.journal().path, [dict(r, t=r["t"] - 31 * 86400) for r in core.journal().all()])
        remove.expire()
        self.assertEqual((core.journal().all(), list(remove._box().iterdir())), ([], []))


class Dump(unittest.TestCase):
    def test_names_the_driver(self):
        d = bytearray(0x9000)
        d[:8] = b"PAGEDU64"
        struct.pack_into("<I", d, 0x38, 0x9F)
        struct.pack_into("<4Q", d, 0x40, 3, 1, 2, 0xFFFFF80012345678)
        struct.pack_into("<I", d, 0xF98, 4)
        names, at = ["ntoskrnl.exe", "hal.dll", "badwifi.sys", "disk.sys", "ndis.sys"], 0x6000
        for i, n in enumerate(names):
            text = n.encode("utf-16-le")
            struct.pack_into("<I", d, at, len(n))
            d[at + 4:at + 4 + len(text)] = text
            entry = 0x3000 + i * 0xB0
            struct.pack_into("<I", d, entry, at)
            struct.pack_into("<Q", d, entry + 0x38, 0xFFFFF80000000000 + i * 0x100000)
            struct.pack_into("<I", d, entry + 0x48, 0x90000)
            at += 0x100
        struct.pack_into("<IIII", d, 0x2028, 0x5000, 0x40, 0x3000, len(names))
        struct.pack_into("<3Q", d, 0x5000, 0xFFFFF80000000010, 0xFFFFF80000200123, 0xFFFFF80000400001)
        got = codes.dump(bytes(d))
        self.assertEqual((got["code"], got["driver"], got["stack"]), (0x9F, "badwifi.sys", ["ntoskrnl.exe", "badwifi.sys", "ndis.sys"]))
        self.assertIsNone(codes.dump(b"nothing" * 2000))
        for cut in range(0, len(d), 997):
            codes.dump(bytes(d[:cut]))      # cut anywhere, it does not break


class Modules(unittest.TestCase):
    def test_each_one_loads_alone(self):
        """One that asks for something of another system does not even start, and the rest hides it."""
        names = sorted(f.stem for f in (ROOT / "app").glob("*.py") if f.stem != "window" and (f.stem != "win" or core.WIN))        # window.py is a program by itself
        code = "import sys; sys.path.insert(0, sys.argv[1]); __import__(sys.argv[2])"
        for i in range(0, len(names), 8):
            some = {n: subprocess.Popen([sys.executable, "-B", "-c", code, str(ROOT / "app"), n], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
                    for n in names[i:i + 8]}
            for n, p in some.items():
                text = p.communicate()[1]
                self.assertEqual((n, p.returncode), (n, 0), text[-600:])


class Parcels(unittest.TestCase):
    """What came with a package goes with it, but not what somebody else needs now."""

    def setUp(self):
        core.save(core.journal().path, [])
        self.here, self.needs, self.asked = {"base", "libold"}, {"scan": {"libscan", "libold"}, "other": {"libscan"}}, []
        for name, f in (("run", self.run_), ("tool", lambda n: n == "apt-get")):
            self.addCleanup(setattr, parcels, name, getattr(parcels, name))
            setattr(parcels, name, f)

    def run_(self, cmd, *_a, **_k):
        if cmd[0] == "dpkg":
            return 0, "amd64\n"
        if cmd[0] == "dpkg-query":
            return 0, "".join(f"ii  {n} {'i386' if n == 'far' else 'amd64'}\n" for n in sorted(self.here)) + "rc  gone amd64\n"
        names = [n for n in cmd[1:] if n in ("scan", "other", "libscan", "libold", "base", "broken")]
        self.asked.append((cmd[-1], "-s" in cmd))
        if "install" in cmd:
            new = {x for n in names for x in (n, *self.needs.get(n, ()))} - self.here
            self.here |= new | {"kernel-of-another"}        # the updates of the system were at it too
            return int("broken" in names), "".join(f"Setting up {n} (1.0) ...\n" for n in new)
        if "purge" in cmd:
            gone = set(names) | {n for n in self.here if self.needs.get(n, set()) & set(names)}
            if "-s" not in cmd:
                self.here -= gone
            return 0, "".join(f"Purg {n} [1.0]\n" for n in gone)
        return 0, ""

    def test_all_of_it_goes(self):
        parcels.put(QUIET, "k", "g", ["scan"])
        self.assertEqual(core.journal().all()[0]["data"], {"at": "scan", "new": ["libscan", "scan"]})
        self.assertEqual(core.journal().undo("g"), (["k"], []))
        self.assertEqual(self.here, {"base", "libold", "kernel-of-another"})

    def test_what_others_need_stays(self):
        parcels.put(QUIET, "k", "g", ["scan"])
        self.here.add("other")
        self.assertEqual(core.journal().undo("g"), (["k"], []))
        self.assertEqual(self.here, {"base", "libold", "libscan", "other", "kernel-of-another"})

    def test_what_goes_wrong_leaves_nothing(self):
        with self.assertRaises(core.Refused):
            parcels.put(QUIET, "k", "g", ["broken"])
        self.assertEqual((core.journal().all(), "broken" in self.here), ([], False))


@unittest.skipUnless(core.LINUX, "Linux only")
class Cold(unittest.TestCase):
    def test_only_what_nobody_touches(self):
        import mmap
        cold, hot = (mmap.mmap(-1, 32 << 20, flags=mmap.MAP_PRIVATE | mmap.MAP_ANONYMOUS, prot=prot) for prot in (mmap.PROT_READ | mmap.PROT_WRITE, mmap.PROT_READ | mmap.PROT_WRITE | mmap.PROT_EXEC))
        for m in cold, hot:       # with different rights they are two areas, and not one
            m.write(b"k" * (32 << 20))
        try:
            Path("/proc/self/clear_refs").write_text("1")
        except OSError:
            self.skipTest("this kernel does not say what is touched")
        hot.seek(0)
        hot.write(b"h" * (32 << 20))
        big = [round((b - a) / (1 << 20)) for a, b in memory._cold(os.getpid())]
        self.assertTrue(any(32 <= n < 60 for n in big), big)
        self.assertLess(sum(big), 62)


class Rules(unittest.TestCase):
    def test_only_good_rules(self):
        self.assertEqual([auto.rule(r) for r in auto.FIRST], auto.FIRST)
        for bad in ({}, None, {"id": "a", "when": "ram", "do": "format"}, {"id": "../a", "when": "ram", "do": "squeeze"}, {"id": "a", "when": "day", "do": "full"}, {"id": "a", "when": "app", "do": "clean"},
                    {"id": "a", "when": "game", "do": "sleep", "names": []}):
            self.assertIsNone(auto.rule(bad), bad)
        self.assertEqual(auto.rule({"id": "a", "when": "ram", "value": 999, "do": "squeeze"})["value"], 60)

    def test_hours(self):
        noon = time.mktime((2026, 3, 10, 12, 30, 0, 0, 0, -1))
        day = {"when": "day", "value": 12}
        self.assertTrue(auto.due(day, noon - 86400, noon))
        self.assertFalse(auto.due(day, noon - 600, noon))
        self.assertFalse(auto.due(day, noon - 86400, noon - 3600))
        self.assertTrue(auto.due(day, noon - 3 * 86400, noon - 3600))     # it was off yesterday
        self.assertFalse(auto.due({"when": "week", "value": 12}, noon - 3 * 86400, noon))

    def test_learns(self):
        m = {}
        waits = [auto.learn(m, 0, 100) or m["wait"] for _ in range(9)]
        self.assertEqual((waits[0], waits[-1]), (480, 4 * 3600))
        auto.learn(m, 50, 100)
        self.assertEqual(m["wait"], 240)

    def test_first_look_starts_nothing(self):
        did, was = [], auto._do
        auto._do = lambda r, *_: did.append(r["id"]) or 0
        try:
            core.USER.mkdir(parents=True, exist_ok=True)
            data = {"on": True, "rules": [dict(r, on=r["when"] in ("day", "week", "month")) for r in auto.FIRST]}
            auto._tick(data, "user", core.USER)
        finally:
            auto._do = was
        self.assertEqual(did, [])

    @unittest.skipUnless(core.LINUX, "the shell part is of Linux")
    def test_shell_look(self):
        box = TMP / "look"
        box.mkdir()
        script = put(box / "look.sh", auto.LOOK + "echo started\n")

        def look():
            return subprocess.run(["sh", str(script), str(box), "root"], capture_output=True, text=True, check=False).stdout.strip()
        put(box / "next", str(int(time.time()) + 999))
        put(box / "low", "0")
        self.assertEqual(look(), "started")      # the PC has just been turned on
        put(box / "boot", Path("/proc/sys/kernel/random/boot_id").read_text())
        self.assertEqual(look(), "")
        put(box / "low", "100")
        self.assertEqual(look(), "started")
        put(box / "low", "0")
        put(box / "next", "5")
        self.assertEqual(look(), "started")
        put(box / "next", str(int(time.time()) + 999))
        lure = put(TMP / "lure.txt", days=2)
        put(box / "decoys.list", f"{lure}\n")
        self.assertEqual(look(), "")
        os.utime(lure, (time.time() + 9, time.time() + 9))      # somebody wrote on a decoy
        self.assertEqual(look(), "started")
        lure.unlink()
        self.assertEqual(look(), "started")
        (box / "decoys.list").unlink()
        put(box / "watch", "")
        self.assertEqual(look(), "started")

    def test_outside_list_is_only_data(self):
        put(TMP / "known/known.json", json.dumps([{"id": "a", "dir": 5}, "x", {"exe": None}]))
        self.assertEqual([g["dir"] for g in auto._games(str(TMP / "known"))], ["5", ""])
        self.assertEqual(auto._games(str(TMP / "nowhere")), [])


class Looking(unittest.TestCase):
    """On the machine where this runs: what only looks has to work and give what the interface expects."""

    def test_memory(self):
        u = memory.usage()
        self.assertTrue(0 < u["used"] < u["total"])
        me = [p for p in memory.processes() if p["pid"] == os.getpid()]
        self.assertEqual(len(me), 1)
        self.assertGreater(me[0]["mem"], 1 << 20)
        for g in memory.apps(least=0):
            if re.search(r"python|systemd|dbus|explorer|launchd", g["name"], re.I):
                self.assertFalse(g["can"], g["name"])

    def test_machine(self):
        f = machine.facts()
        self.assertTrue(f["system"] and f["cpu"] and f["ram"] > 1 << 27 and f["threads"] >= 1, f)
        self.assertGreater(machine.disk()["total"], 1 << 30)

    def test_lists(self):
        for rows, keys in ((clean.listing(), ("id", "size", "advised")), (startup.listing(), ("id", "on", "root")), (tweaks.listing(), ("id", "on", "level")), (games.games(), ("id", "name")), (remove.apps(), ("id", "name", "size"))):
            for r in rows:
                self.assertTrue(all(k in r for k in keys), r)
        self.assertGreater(len(remove.apps()), 3)
        self.assertGreater(len(tweaks.listing()), 2)

    def test_repair_scan(self):
        got = repair.scan(QUIET, {})
        self.assertGreater(len(got["repairs"]), 4)
        json.dumps(got)

    def test_drivers_scan(self):
        got = drivers.scan(QUIET, {})
        json.dumps(got)
        if not core.MAC:
            self.assertGreater(len(got["devices"]), 0)


if __name__ == "__main__":
    unittest.main()
