# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""What can be proved without touching the PC: everything happens in a temporary folder. Windows, Linux and macOS.
python -m unittest discover -s tests"""
import ast
import contextlib
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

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
import server  # noqa: E402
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
        link(box / "door", outside)
        link(box / "a/door", outside)
        put(box / "new.tmp", days=-9)
        with mock.patch("time.time", lambda now=time.time() + 9 * 86400: now):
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

    def test_two_windows_putting_it_back_at_once(self):
        """What the other one put back meanwhile is not a failure, and it is not put back twice."""
        for n in "ab":
            self.j.add(n, "cmd", {"at": n, "back": [sys.executable, "-c", ""]})
        was = core._undoer

        def slow(kind):
            self.j.drop(self.j.all()[0]["id"])      # while «b» goes back, the other window finishes with «a»
            return was(kind)
        core._undoer = slow
        try:
            self.assertEqual(self.j.undo(), (["b"], []))
        finally:
            core._undoer = was
        self.assertEqual(self.j.all(), [])

    def test_broken_journal_stops_changes(self):
        for p in (self.j.path, self.j.twin):
            p.write_text("[{broken")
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

    def test_what_goes_back_only_when_the_pc_starts_again(self):
        """Windows goes on using a driver that was taken out, and does not look at some adjustments, until then: whoever undoes it has to be told."""
        import auto
        for key, group, again in (("pagefile", "boost", True), ("ads", "boost", False), ("dr.done", "drivers", True), ("x", "mode", False)):
            self.j.add(key, "none", {"at": key}, group)
            with mock.patch.object(auto, "journal", lambda: core.Journal(self.j.path)):
                got = auto._undo({"ids": [r["id"] for r in self.j.all()]})
            self.assertEqual((key, got["undone"], got["restart"]), (key, 1, again))
        text = (ROOT / "app" / "tweaks.py").read_text("utf-8")
        self.assertEqual(set(re.findall(r'^@tweak\("(\w+)".*restart=True', text, re.M)), core.AT_START)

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

    def test_the_folder_of_the_taskbar_is_not_made(self):
        """Windows 11 does not let it be taken out again: it would be left behind, empty."""
        import tweaks
        with mock.patch.object(tweaks, "ADVANCED", self.TOP + r"\bar"):
            tweaks.of_taskbar("t", "one")
            self.assertEqual((self.win.there(self.TOP + r"\bar"), core.journal().all()), (False, []))
            self.win.put(self.TOP + r"\bar", "hers", 1, 4)
            tweaks.of_taskbar("t", "one")
            self.assertEqual(self.win.values(self.TOP + r"\bar"), {"hers": 1, "one": 0})
            core.journal().undo()
            self.assertEqual(self.win.values(self.TOP + r"\bar"), {"hers": 1})

    def test_a_restore_point_only_where_windows_keeps_them(self):
        """Measured in Windows 10: where nobody has set the protection up it fails, and leaves it written as off."""
        often, seen = "SystemRestorePointCreationFrequency", []

        def ps(*_):
            seen.append((self.win.values(self.TOP).get(often), [r["group"] for r in core.journal().all()]))
            return 0, "made"
        with mock.patch.object(self.win, "RESTORE", self.TOP), mock.patch.object(self.win, "ps", ps):
            self.assertEqual((self.win.restore_point(), self.win.there(self.TOP)), (False, False))
            self.win.put(self.TOP, "RPSessionInterval", 0, 4)
            self.assertEqual((self.win.restore_point(), self.win.values(self.TOP), seen), (False, {"RPSessionInterval": 0}, []))
            self.win.put(self.TOP, "RPSessionInterval", 1, 4)
            for before in ({}, {often: 5}):
                for n, v in before.items():
                    self.win.put(self.TOP, n, v, 4)
                self.assertTrue(self.win.restore_point())
                self.assertEqual((seen.pop(), self.win.values(self.TOP), core.journal().all()), ((0, ["point"]), {"RPSessionInterval": 1, **before}, []))
            self.win.set_reg("point", self.TOP, often, 0, group="point")        # the light went out meanwhile, and now it is asked for again
            self.assertTrue(self.win.restore_point())
            self.assertEqual((self.win.values(self.TOP)[often], core.journal().all()), (5, []))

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

    def test_too_much_to_look_at_it_all(self):
        """Then nobody says that there are no passwords inside."""
        put(self.base / "Zorro Player/a/b/c")
        self.assertFalse(remove.precious(self.base / "Zorro Player"))
        real = remove._list
        with mock.patch.object(remove, "_list", lambda f: real(f) * 30000):
            self.assertTrue(remove.precious(self.base / "Zorro Player"))

    @unittest.skipUnless(core.MAC, "of Mac")
    def test_another_program_that_starts_the_same(self):
        for n in ("com.zorro.player.plist", "com.zorro.player.helper.plist", "com.zorro.player.canary.plist"):
            put(self.home / "Library/Preferences" / n)
        a, canary = {**self.app, "bundle": "com.zorro.player", "cmd": ""}, {**self.app, "id": "x:c", "name": "Canary", "bundle": "com.zorro.player.canary", "cmd": ""}
        found = lambda o: {os.path.basename(x["at"]) for x in remove.leftovers(a, o) if x["at"].startswith(str(self.home))}  # noqa: E731
        self.assertEqual(found([]) - found([canary]), {"com.zorro.player.canary.plist"})

    def test_expires(self):
        put(self.base / "Zorro Player/a")
        remove.quarantine("Zorro", [{"kind": "file", "at": str(self.base / "Zorro Player")}], "user")
        remove.expire()
        self.assertEqual(len(core.journal().all()), 1)
        for days, left in ((31, 1), (32.5, 0)):
            with mock.patch("time.time", lambda now=time.time() + days * 86400: now):
                remove.expire()
            self.assertEqual((len(core.journal().all()), len(list(remove._box().iterdir()))), (left, left))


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
        names = sorted(f.stem for f in (ROOT / "app").glob("*.py") if f.stem != "window" and (f.stem not in ("win", "person") or core.WIN))        # window.py is a program by itself
        code = "import sys; sys.path.insert(0, sys.argv[1]); __import__(sys.argv[2])"
        for i in range(0, len(names), 8):
            some = {n: subprocess.Popen([sys.executable, "-B", "-c", code, str(ROOT / "app"), n], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
                    for n in names[i:i + 8]}
            for n, p in some.items():
                text = p.communicate()[1]
                self.assertEqual((n, p.returncode), (n, 0), text[-600:])


class Console(unittest.TestCase):
    def test_how_each_change_is_called(self):
        import cli
        cli.LANG[0] = "en"
        self.addCleanup(cli.LANG.__setitem__, 0, cli.LANG[0])
        book = json.loads((ROOT / "ui/lang/en.json").read_text(encoding="utf-8"))
        a_fix = next(k[3:] for k in sorted(book) if k.startswith("rp."))
        for group, key, name in (
            ("repair", "ms.t", book["ms.t"]), ("repair", "ms.boot", book["ms.boot"]), ("repair", a_fix, book[f"rp.{a_fix}"]),
            ("boost", "gpu:C:\\g\\a.exe", book["ga.gpu.fast"]), ("mode", "anything", book["hi.mode"]),
            ("startup", "start:user|/home/a/.config/autostart/Some App.desktop|Some App.desktop", "Some App"),
            ("startup", "start:HKCU|Run|OneDrive", "OneDrive"), ("wall", "wall:Firefox", "Firefox"), ("odd", "nobody.knows", "nobody.knows")):
            self.assertEqual(cli.called({"group": group, "key": key}), name)


class Old(unittest.TestCase):
    """The oldest Python that Kernice says it works with is 3.8: nothing newer may slip in."""

    def test_nothing_newer_than_3_8(self):
        import ast
        newer = {"removesuffix", "removeprefix", "is_relative_to", "with_stem", "hardlink_to", "readlink_to", "pairwise", "batched",
                 "bit_count", "to_thread", "TaskGroup", "ExceptionGroup", "tomllib", "zoneinfo", "graphlib", "walk_up", "file_digest"}
        for f in sorted((ROOT / "app").glob("*.py")):
            tree = ast.parse(f.read_text(encoding="utf-8"), feature_version=(3, 8))
            for n in ast.walk(tree):
                name = n.attr if isinstance(n, ast.Attribute) else n.names[0].name if isinstance(n, ast.Import) else getattr(n, "module", None) if isinstance(n, ast.ImportFrom) else None
                self.assertNotIn(name, newer, f"{f.name}:{getattr(n, 'lineno', 0)}")
                if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "zip":
                    self.assertNotIn("strict", [k.arg for k in n.keywords], f"{f.name}:{n.lineno}")

    def test_no_name_twice(self):
        """The second one would take the place of the first without a word."""
        import ast
        for f in sorted((ROOT / "app").glob("*.py")):
            seen = set()
            for n in ast.parse(f.read_text(encoding="utf-8")).body:
                names = {t.id for t in n.targets if isinstance(t, ast.Name)} if isinstance(n, ast.Assign) else {n.name} if isinstance(n, (ast.FunctionDef, ast.ClassDef)) else set()
                self.assertEqual(names & seen - {"_"}, set(), f"{f.name}:{n.lineno}")
                seen |= names


class Excused(unittest.TestCase):
    def test_what_windows_changes_by_itself_is_not_ours(self):
        """The test that turns Windows off and on again forgives these places. If Kernice ever writes in one of them, nobody would see that it does not go back."""
        excuse = re.search(r"^STARTS = .*?\)$", (ROOT / "tests" / "parts.py").read_text(encoding="utf-8"), re.M | re.S)[0]
        app = "\n".join(f.read_text(encoding="utf-8") for f in (ROOT / "app").glob("*.py")).lower()
        for name in ("StartOverride", "ClipSVC", "LastBootShutdown", "DirtyShutdown", "IntegrityServices", "Wosc", "VFUProvider", "Gather", "mssmbios", "LsaPid", "VolatileNotifications",
                     "DeviceGuard", "Winresume", "ProductPolicy", "POSTTime", "rdyboost", "EventThrottleState", "BitBucket", "BGFX", "7746D80F"):
            self.assertIn(name, excuse)
            self.assertNotIn(name.lower(), app)
        self.assertIn("LogonUI", excuse)      # it is also a program, one that is never closed, and app/ does name it: only its place in the registry is looked for
        self.assertNotIn(r"authentication\logonui", app)
        self.assertEqual(len(re.findall(r"set_reg\(\w+, advanced|set_reg\([^)]*explorer\\advanced", app)), 1)      # only through `of_taskbar`, that looks first
        for line in app.splitlines():
            if "rpsessioninterval" in line:       # it is read, never written
                self.assertIn('get(restore, "rpsessioninterval")', line)


class Asking(unittest.TestCase):
    def orders(self):
        """Every order of PowerShell that is written in app/, with the file it is in."""
        for f in sorted((ROOT / "app").glob("*.py")):
            for n in ast.walk(ast.parse(f.read_text("utf-8"))):
                if isinstance(n, ast.Constant) and isinstance(n.value, str) and f.name != "core.py":
                    for m in core.PS_ORDER.finditer(n.value):
                        if m[0] not in ("Update-Settings", "Update-Package"):       # these are of other programs
                            yield f.name, m[0], m[1]

    def test_powershell_is_told_where_everything_is(self):
        """If not, it looks for it in all its parts: 22 s each time in a new Windows 11."""
        known = set(core.PS_BASE.split()) | {x for has in core.PS_PARTS.values() for x in has.split()}
        self.assertGreater(len(list(self.orders())), 80)
        self.assertEqual([x for x in self.orders() if x[2] not in known], [])
        for script, want in (("Get-Volume | Select-Object Size", ["CimCmdlets", "Storage"]), ("@(Get-WinEvent -FilterHashtable @{ProviderName='Microsoft-Windows-WHEA-Logger'})", ["CimCmdlets", "Microsoft.PowerShell.Diagnostics"]), ("$x.Count", [])):
            got = core.ps_with(script)
            self.assertTrue(got.endswith(";" + script), got)
            self.assertEqual(re.search(r"Import-Module (\S+)", got)[1].split(",")[2:], want)
        self.assertEqual(core.ps_with("Get-Nonsense; Get-Volume"), "Get-Nonsense; Get-Volume")

    @unittest.skipUnless(core.WIN, "only in Windows")
    def test_and_everything_is_where_it_is_told(self):
        parts = {x: p for p, has in core.PS_PARTS.items() for x in has.split()}
        orders = sorted({(name, parts.get(x, "")) for _, name, x in self.orders()})
        got = {r["n"].lower(): r["m"] for r in core.psj("$env:K_N -split ',' | ForEach-Object { $c = Get-Command $_; @{n=$_; m=[string]$c.ModuleName} }; $null = 'Get-Nonsense'", 300, K_N=",".join(n for n, _ in orders))}
        for name, part in orders:
            if got.get(name.lower()):      # not every Windows has all of them
                self.assertIn(got[name.lower()].replace("ConfigDefender", "Defender"), (part,) if part else ("Microsoft.PowerShell.Core", "Microsoft.PowerShell.Utility", "Microsoft.PowerShell.Management"), name)

    def test_what_powershell_answers(self):
        """One thing, several, none, a warning around it, or a list written as PowerShell 5 does."""
        was = core.ps
        try:
            for said, want in (('{"A":1}', [{"A": 1}]), ('[{"A":1},{"A":2}]', [{"A": 1}, {"A": 2}]), ("", []), ("null", []), ("WARNING: old\n[1,2]\n", [1, 2]), ("[null,3]", [3]), ("Access denied", []),
                               ('{"value":[{"A":1}],"Count":1}', [{"A": 1}]), ('{"P":{"value":["x","y"],"Count":2}}', [{"P": ["x", "y"]}])):
                core.ps = lambda *a, said=said, **k: (0, said)
                self.assertEqual(core.psj("Get-Thing"), want, said)
        finally:
            core.ps = was
        self.assertEqual([core.many(x) for x in (None, [], [1], 1, {"a": 1})], [[], [], [1], [1], [{"a": 1}]])


class Administrator(unittest.TestCase):
    def test_stop_reaches_the_other_side(self):
        """Two processes, as they are in truth: only the question for the password is missing."""
        there = """
import sys, time
sys.path.insert(0, sys.argv[1])
import core
core.is_admin = lambda: True
def slow(ctx, args):
    ctx.say("sd.working")
    end = time.monotonic() + args["most"]
    while time.monotonic() < end:
        if ctx.stop.is_set():
            raise core.Refused("job.stopped")
        time.sleep(.05)
    return {"n": 1}
core.ACTIONS["slow"] = {"root": slow}
sys.exit(core.root_main(*sys.argv[2:6]))"""

        def start(cmd):
            p = subprocess.Popen([sys.executable, "-c", there, str(core.APP), *cmd[-4:]])
            self.addCleanup(p.wait)

            def wait(seconds):
                with contextlib.suppress(subprocess.TimeoutExpired):
                    return p.wait(seconds)
            return wait
        said, stop = [], threading.Event()
        with mock.patch.object(core, "_start_windows" if core.WIN else "_start_unix", start):
            self.assertEqual(core.as_root("slow", {"most": 0}, core.Ctx(said.append)), {"n": 1})
            began, ctx = time.monotonic(), core.Ctx(lambda e: e.get("k") == "sd.working" and stop.set(), stop)
            with self.assertRaises(core.Refused) as e:
                core.as_root("slow", {"most": 30}, ctx)
        self.assertEqual((e.exception.key, time.monotonic() - began < 20, said[-1]["k"]), ("job.stopped", True, "sd.working"))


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
        if "-d" in cmd:
            return 0, ""        # it only downloads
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


@unittest.skipIf(core.WIN, "the browsers of this test are little files of Unix")
class Window(unittest.TestCase):
    """The browser that shows it."""

    def setUp(self):
        self.at = Path(tempfile.mkdtemp(dir=TMP))

    def browser(self, name, text):
        (self.at / name).write_text("#!/bin/sh\n" + text + "\n")
        (self.at / name).chmod(0o755)
        return str(self.at / name)

    def test_one_that_falls_leaves_its_place_to_the_next(self):
        opened, said = [], self.at / "said"
        falls, broken, good = self.browser("falls", "kill -TRAP $$"), str(self.at / "not there"), self.browser("good", f'echo "$1" > "{said}"; exec sleep 20')

        def see():
            for _ in range(600):      # a Mac that is busy needs more than ten seconds to start a program
                if opened or said.is_file() and said.read_text().strip():
                    break
                time.sleep(0.1)
            server.gone[0] = 1.0      # as if the person had taken Kernice away: it closes at once
        for left, asked in (([falls, broken, good], []), ([falls], [mock.ANY])):
            opened.clear()
            said.write_text("")
            with mock.patch.multiple(server, _own=lambda _u: None, _browsers=lambda left=left: left, open_url=opened.append, gone=[0.0], ONCE=["once"], last=[time.time()], leaving=[0.0], USER=self.at), mock.patch.object(server.setup, "last_trace", lambda: False):
                eye = threading.Thread(target=see)
                eye.start()
                server.serve()
                eye.join()
            self.assertEqual((opened, said.read_text().startswith("--app=http://127.0.0.1:")), (asked, not asked))

    @unittest.skipUnless(sys.platform == "linux", "of Linux")
    def test_the_one_of_snap_is_not_used(self):
        self.browser("chromium", "exec /snap/bin/chromium \"$@\"")
        good = self.browser("google-chrome", "true")
        os.symlink(good, self.at / "google-chrome-stable")
        with mock.patch.dict(os.environ, {"PATH": str(self.at)}):
            self.assertEqual(server._browsers(), [str(self.at / "google-chrome")])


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

    def test_the_mac_that_already_asks_is_left_alone(self):
        """Measured: with macOS already short of memory, asking for it again only made programs take longer to open."""
        did, rule = [], {"id": "ram", "when": "ram", "value": 15, "do": "squeeze"}
        for level, times in (("4", 0), ("2", 0), ("1", 1), ("sysctl: unknown oid", 2)):
            with mock.patch.multiple(auto.memory, MAC=True, run=lambda *_a, _l=level, **_k: (0, _l + "\n"), squeeze=lambda *_a: did.append(1) or {"freed": 5}):
                self.assertEqual((auto._do(rule, {}, {}), len(did)), (0 if level in ("4", "2") else 5, times))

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
