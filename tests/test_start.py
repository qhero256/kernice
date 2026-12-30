# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""What starts with the session, the modes, the icon and what is remembered between one time and the next. Nothing of the PC is touched."""
import os
import plistlib
import re
import shutil
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

TMP = Path(os.path.realpath(tempfile.mkdtemp(prefix="kernice-")))
os.environ["KERNICE_STATE"] = str(TMP / "state")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
import battery  # noqa: E402
import clean  # noqa: E402
import core  # noqa: E402
import modes  # noqa: E402
import startup  # noqa: E402
import tray  # noqa: E402
import tweaks  # noqa: E402

RUN = r"HKCU\Software\Microsoft\Windows\CurrentVersion\Run"


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


class Case(unittest.TestCase):
    def setUp(self):
        shutil.rmtree(TMP / "state", ignore_errors=True)
        core.STATE.mkdir(parents=True)
        core.USER.mkdir(parents=True, exist_ok=True)
        self.d, self.calls = Path(tempfile.mkdtemp(dir=TMP)), []

    def swap(self, what, **names):
        for name, value in names.items():
            p = mock.patch.object(what, name, value, create=True)
            p.start()
            self.addCleanup(p.stop)

    def system(self, module, which):
        self.swap(module, WIN=which == "windows", MAC=which == "mac", LINUX=which == "linux")

    def program(self, *path, text="#!/bin/sh\n"):
        at = self.d.joinpath(*path)
        at.parent.mkdir(parents=True, exist_ok=True)
        at.write_text(text)
        at.chmod(0o755)
        return str(at)

    def refused(self, key, f, *a):
        with self.assertRaises(core.Refused) as e:
            f(*a)
        self.assertEqual(e.exception.key, key)


class Add(Case):
    def setUp(self):
        super().setUp()
        self.swap(startup, HOME=self.d / "home", _heavy=dict)

    def rows(self):
        return [r for r in startup.listing() if r["root"] is False]

    @unittest.skipIf(core.WIN, "names that Windows does not allow")
    def test_linux(self):
        self.system(startup, "linux")
        folder = self.d / "home/.config/autostart"
        for name in ("Some App", "co$HOME", "ti`k", "ba\\ck", "ñandú.sh"):
            path = self.program("bin", name)
            startup.add(None, {"path": path})
            made = max(folder.iterdir(), key=lambda f: f.stat().st_mtime_ns)
            line = re.search(r'(?m)^Exec="(.*)"$', made.read_text("utf-8"))[1]
            for _ in range(2):      # the rules of these files: first the ones of the text, then the ones of the order
                self.assertFalse(re.search(r"(?<!\\)(?:\\\\)*\\[^\\$`]", line), line)
                line = re.sub(r"\\(.)", r"\1", line)
            self.assertEqual(line, path)
        self.assertEqual(len(list(folder.iterdir())), 5)

    def test_two_that_are_called_the_same(self):
        self.system(startup, "linux")
        self.swap(startup.os, access=lambda *_a: True)
        one, two = self.program("one", "run.sh"), self.program("two", "run.sh")
        for path in (one, two, one, two):
            startup.add(None, {"path": path})
        self.assertEqual(sorted(f.name for f in (self.d / "home/.config/autostart").iterdir()), ["run-2.desktop", "run.desktop"])
        self.assertEqual(len(core.journal().all()), 2)
        core.journal().undo("startup")
        self.assertFalse((self.d / "home/.config/autostart/run.desktop").exists() or (self.d / "home/.config/autostart/run-2.desktop").exists())

    def test_an_app_of_the_menu(self):
        """What said «not now» in it is taken off, or it would be added and never start."""
        self.system(startup, "linux")
        path = self.program("some.desktop", text="[Desktop Entry]\nName=Some\nHidden = true\nNoDisplay=true\nExec=some --quiet\n")
        startup.add(None, {"path": path})
        self.assertEqual((self.d / "home/.config/autostart/some.desktop").read_text(), "[Desktop Entry]\nName=Some\nExec=some --quiet\n")
        self.assertEqual([(r["id"], r["name"], r["on"], r["also"]) for r in self.rows() if r["id"] == "some.desktop"], [("some.desktop", "Some", True, "some")])
        self.refused("err.noapp", startup.add, None, {"path": self.program("none.desktop", text="[Desktop Entry]\nName=None\n")})

    def test_mac(self):
        self.system(startup, "mac")
        self.swap(startup, run=lambda *_a, **_k: (0, ""))
        self.swap(startup.os, getuid=lambda: 501)
        for folder in ("one", "two & more"):
            path = str(self.d / folder / "Some.app")
            os.makedirs(path)
            startup.add(None, {"path": path})
            startup.add(None, {"path": path})
        made = sorted((self.d / "home/Library/LaunchAgents").iterdir())
        self.assertEqual([plistlib.loads(f.read_bytes())["ProgramArguments"] for f in made], [["/usr/bin/open", "-a", str(self.d / x / "Some.app")] for x in ("two & more", "one")])
        self.assertEqual({(r["name"], r["also"], r["on"]) for r in self.rows() if "net.qhero.start" in r["id"]}, {("Some", "some", True)})

    def test_windows(self):
        table = {}
        there = types.SimpleNamespace(get=lambda k, n, d=None: table.get((k, n), d), set_reg=lambda _key, k, n, v, *_a: table.update({(k, n): v}), winreg=types.SimpleNamespace(REG_SZ=1))
        self.system(startup, "windows")
        self.swap(startup, win=there)
        paths = [self.program("one", "Some.exe"), self.program("two", "Some.exe"), self.program("do.bat")]
        for path in (*paths, *paths):
            startup.add(None, {"path": path})
        self.assertEqual(table, {(RUN, "Some"): f'"{paths[0]}"', (RUN, "Some-2"): f'"{paths[1]}"', (RUN, "do"): f'explorer.exe "{paths[2]}"'})
        self.assertEqual([startup._exe(x) for x in (r'explorer.exe "C:\a b\do.bat"', r'"C:\a b\Some.exe" -q', r"C:\a b\Some.exe -q", "explorer.exe")], ["do.bat", "Some.exe", "Some.exe", "explorer.exe"])

    def test_what_is_not_a_program(self):
        for which in ("linux", "mac", "windows"):
            self.system(startup, which)
            for path in ("", "some", str(self.d / "none.exe"), str(self.d), self.program("a%b.exe"), None):
                self.refused("err.noapp", startup.add, None, {"path": path})

    def test_off_and_on_again(self):
        self.system(startup, "linux")
        self.swap(tweaks, HOME=self.d / "home")
        path = self.program("some.desktop", text="[Desktop Entry]\nName=Some\nExec=some\nHidden = false\n")
        startup.add(None, {"path": path})
        for on in (False, True, False):
            startup._set("user", {"id": "some.desktop", "on": on})
            self.assertEqual([r["on"] for r in self.rows() if r["id"] == "some.desktop"], [on])
            self.assertLessEqual((self.d / "home/.config/autostart/some.desktop").read_text().count("Hidden"), 1)


@unittest.skipIf(core.WIN, "the folders of Linux")
class Charge(Case):
    """The limit of charge, against batteries as strict as the real ones: the start is never above the end, and some only know 80 and 100."""

    def setUp(self):
        super().setUp()
        self.system(battery, "linux")
        self.supply = self.d / "power_supply"
        self.swap(battery, SUPPLY=self.supply, RULE=self.d / "rules.d/61.rules", FILE=core.STATE / "battery.json")
        self.only = range(1, 101)
        write = Path.write_text

        def strict(f, text, *a, **k):
            if f.name == battery_end(f) and (int(text) not in self.only or int(text) <= int(read(f.with_name(f.name.replace("end", "start").replace("stop", "start"))) or -1)):
                raise OSError(22, "Invalid argument")
            if f.name.endswith("start_threshold") and int(text) >= int(read(f.with_name("charge_control_end_threshold"))):
                raise OSError(22, "Invalid argument")
            return write(f, text, *a, **k)
        self.write, read = write, core.read
        battery_end = lambda f: f.name if f.name in ("charge_control_end_threshold", "charge_stop_threshold") else ""  # noqa: E731
        self.swap(Path, write_text=strict)

    def bat(self, name="BAT0", **files):
        for k, v in {"type": "Battery", **files}.items():
            f = self.supply / name / k
            f.parent.mkdir(parents=True, exist_ok=True)
            self.write(f, f"{v}\n")

    def now(self, name="BAT0"):
        return tuple(core.read(self.supply / name / f"charge_control_{x}_threshold") for x in ("start", "end"))

    def test_there_and_back(self):
        self.bat(charge_control_start_threshold=90, charge_control_end_threshold=95)
        self.bat("BAT1", charge_control_start_threshold=0, charge_control_end_threshold=100)
        self.bat("mouse", scope="Device", charge_control_end_threshold=100)
        for n in (80, 60, 100, 90, 80):
            self.assertEqual(battery._set(None, {"limit": n}), {"limit": n})
            self.assertEqual((self.now(), self.now("BAT1")), ((str(n - 5 if n < 100 else 0), str(n)),) * 2)
        self.assertEqual(core.read(self.supply / "mouse/charge_control_end_threshold"), "100")
        rule = battery.RULE.read_text()
        both = 'ATTR{charge_control_end_threshold}!="80", ATTR{charge_control_start_threshold}="0", ATTR{charge_control_end_threshold}="80", ATTR{charge_control_start_threshold}="75"'
        self.assertEqual(re.findall(r'KERNEL=="(\w+)", (.+)$', rule, re.M), [("BAT0", both), ("BAT1", both)])
        self.assertEqual(core.journal().undo("battery")[1], [])
        self.assertEqual((self.now(), self.now("BAT1"), battery.RULE.exists()), (("90", "95"), ("0", "100"), False))

    def test_the_one_that_only_knows_two(self):
        self.only = (80, 100)
        self.bat(charge_control_start_threshold=0, charge_control_end_threshold=100)
        self.assertEqual(battery._set(None, {"limit": 60}), {"limit": 80})
        self.assertEqual(self.now(), ("75", "80"))

    def test_the_one_that_does_not_let_itself(self):
        self.only = ()
        self.bat(charge_control_start_threshold=70, charge_control_end_threshold=90)
        self.refused("err.nobattery", battery._set, None, {"limit": 80})
        self.assertEqual((self.now(), battery.RULE.exists()), (("70", "90"), False))
        self.refused("err.unknown", battery._set, None, {"limit": 20})

    def test_whole_this_time(self):
        self.bat(charge_control_end_threshold=100)
        battery._set(None, {"limit": 80})
        battery._set(None, {"limit": 100, "once": True})
        self.assertEqual(battery._linux_get()[0], 100)
        with mock.patch("sensors.live", lambda: {"battery": {"pct": 97}}):
            battery.tick()
            self.assertEqual(battery._linux_get()[0], 100)
        with mock.patch("sensors.live", lambda: {"battery": {"pct": 100}}):
            battery.tick()
        self.assertEqual(battery._linux_get()[0], 80)
        self.write(self.supply / "BAT0/charge_control_end_threshold", "100\n")         # the laptop forgot it
        battery.tick()
        self.assertEqual(battery._linux_get()[0], 80)

    def test_by_kinds(self):
        self.bat(charge_types="Fast [Standard] Long_Life")
        battery._set(None, {"limit": 80})
        self.assertEqual(core.read(self.supply / "BAT0/charge_types"), "Long_Life")
        self.assertEqual(core.journal().undo("battery")[1], [])
        self.assertEqual(core.read(self.supply / "BAT0/charge_types"), "Standard")


class Modes(Case):
    def setUp(self):
        super().setUp()
        self.system(modes, "linux")
        self.kept = {"org.gnome.settings-daemon.plugins.color night-light-enabled": "false"}
        self.fails = set()

        def run(cmd, *_a, env=None, **_k):
            self.calls.append(cmd)
            if cmd[0] != "gsettings" or env or cmd[2] + " " + cmd[3] in self.fails:
                return 1, ""
            if cmd[1] == "set":
                self.kept[cmd[2] + " " + cmd[3]] = cmd[4]
            return 0, self.kept.get(cmd[2] + " " + cmd[3], "'old'") + "\n"
        self.swap(modes, run=run, tool=lambda n: n if n == "gsettings" else None)
        self.swap(core, run=run, ok=lambda *a, **k: run(*a, **k)[0] == 0)
        p = mock.patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": "ubuntu:GNOME", "XDG_SESSION_TYPE": "wayland"})
        p.start()
        self.addCleanup(p.stop)

    def test_reading_and_back(self):
        was = dict(self.kept)
        self.assertEqual(modes._mode_user(None, {"to": "read"})["did"], ["md.light", "md.quiet"])
        self.assertEqual((modes.state()["mode"], self.kept["org.gnome.settings-daemon.plugins.color night-light-enabled"], self.kept["org.gnome.desktop.notifications show-banners"]), ("read", "true", "false"))
        modes._mode_user(None, {"to": "even"})
        self.assertEqual((modes.state()["mode"], {k: v for k, v in self.kept.items() if v != "'old'"}, core.journal().all()), ("even", was, []))

    def test_what_cannot_be_leaves_nothing_behind(self):
        """Half of the warm light could be there when the other half says no."""
        self.fails = {"org.gnome.settings-daemon.plugins.color night-light-enabled", "org.gnome.desktop.notifications show-banners"}
        self.refused("err.nolight", modes._mode_user, None, {"to": "read"})
        self.assertEqual((modes.state()["mode"], {v for v in self.kept.values()} - {"'old'", "false"}, core.journal().all()), ("even", set(), []))

    def test_the_newest_of_the_two_rules(self):
        core.save(core.STATE / "mode.json", {"mode": "max", "t": 5})
        core.save(core.USER / "mode.json", {"mode": "read", "t": 9})
        self.assertEqual(modes.state()["mode"], "read")
        core.save(core.STATE / "mode.json", {"mode": "nobody knows", "t": 11})
        self.assertEqual(modes.state()["mode"], "even")
        modes.off()
        self.assertEqual((modes.state()["mode"], modes.state()["since"]), ("even", 0))

    def test_warm_and_only_once(self):
        old = [i * 257 for i in range(256)] * 3
        got = modes.warm(old)
        self.assertEqual((len(got), got[255], got[511] < 65535, got[767] < got[511], got[0]), (768, 65535, True, True, 0))
        self.assertTrue(all(abs(v - i % 256 * 257) < 32768 for i, v in enumerate(got)))        # further than that, Windows says no

    def test_at_full_power_with_heat_or_without_battery(self):
        import sensors
        back = []
        self.swap(modes, _mode_root=lambda _c, a: back.append(a["to"]), _low=lambda: None)
        hot = {"temps": [{"part": "cpu", "state": "hot"}]}
        self.swap(sensors, live=lambda: hot)
        core.save(core.STATE / "mode.json", {"mode": "max", "t": 5})
        self.assertEqual((modes.tick(), modes.tick(), back), (None, "au.modehot", ["even"]))
        self.swap(modes, _low=lambda: 18)
        self.assertEqual(modes.tick(), "au.modelow")
        core.save(core.STATE / "mode.json", {"mode": "save", "t": 6})
        self.assertIsNone(modes.tick())


class Rest(Case):
    def test_the_icon_is_of_each_one(self):
        started, gone = [], []
        self.swap(tray, _start=lambda cmd, *_a, **_k: started.append(cmd), stop=lambda: gone.append(1), MAC=False)
        self.assertEqual((tray.switch(False), tray.shown(), len(gone)), ({"on": False}, False, 1))
        self.assertEqual((tray.switch(True), tray.shown(), len(started)), ({"on": True}, True, 1))
        self.assertIn("import tray", started[0][-1])

    def test_only_a_folder_of_temporary_files(self):
        home = str(clean.home())
        good, bad = os.path.join(home, "x", "Temp"), ["", "Temp", home, os.path.abspath(os.sep), os.path.join(home, "Templates"), os.path.join(home, "AppData", "Local", "Temp"), os.path.join(home, "Temp", "work")]
        self.assertEqual((clean.temporary(good), [p for p in bad if clean.temporary(p)]), ([good], []))
        self.assertNotEqual(clean.temporary(os.path.join(home, "[a]", "tmp"))[0], os.path.join(home, "[a]", "tmp"))      # it is a name, not a pattern

    def test_a_setting_of_the_mac(self):
        kept = {"dom one": ("boolean", "1"), "dom two": ("integer", "4"), "dom same": ("boolean", "0")}

        def run(cmd, *_a, **_k):
            self.calls.append(cmd)
            kind, value = kept.get(f"{cmd[2]} {cmd[3]}", (None, None))
            if cmd[1] == "read":
                return (0, value + "\n") if value else (1, "does not exist")
            if cmd[1] == "read-type":
                return (0, f"Type is {kind}\n") if kind else (1, "")
            return 0, ""
        self.swap(tweaks, run=run)
        for name, kind, value in (("one", "bool", "false"), ("two", "int", "9"), ("none", "float", "0.1"), ("same", "bool", "false")):
            tweaks.default(name, "dom", name, kind, value)
        self.assertEqual([r["data"]["back"] for r in core.journal().all()], [["defaults", "write", "dom", "one", "-bool", "true"], ["defaults", "write", "dom", "two", "-int", "4"], ["defaults", "delete", "dom", "none"]])
        self.assertEqual([c for c in self.calls if c[1] == "write"], [["defaults", "write", "dom", "one", "-bool", "false"], ["defaults", "write", "dom", "two", "-int", "9"], ["defaults", "write", "dom", "none", "-float", "0.1"]])

    def test_the_dock_is_seen_as_it_was(self):
        """Going back, the Dock starts again only once, and when all of it is back."""
        def run(cmd, *_a, **_k):
            self.calls.append(cmd)
            return (1, "does not exist") if cmd[1].startswith("read") else (0, "")
        self.swap(tweaks, run=run)
        self.swap(core, run=run, settled=lambda _near: None)
        tweaks.effects_mac()
        self.calls.clear()
        self.assertEqual(core.journal().undo("boost", "effects")[1], [])
        self.assertEqual([c[0] if c[0] == "killall" else c[3] for c in self.calls], ["expose-animation-duration", "launchanim", "killall", "NSAutomaticWindowAnimationsEnabled"])


if __name__ == "__main__":
    unittest.main()
