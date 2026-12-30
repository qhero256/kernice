# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""The help for a PC without a mouse or a keyboard, with a made-up desktop: nothing of this PC is changed. What does change it (the
structures and pointers of Windows) only runs in the machines of GitHub, and puts it back."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

TMP = Path(os.path.realpath(tempfile.mkdtemp(prefix="kernice-")))
os.environ["KERNICE_STATE"] = str(TMP / "state")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))

import core  # noqa: E402
import hands  # noqa: E402

QUIET = core.Ctx(lambda e: None)
CI = bool(os.environ.get("GITHUB_ACTIONS"))
A11Y = "org.cinnamon.desktop.a11y."


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


def rows():
    return [r for r in core.journal().all() if r["group"] == "hands"]


@unittest.skipIf(core.WIN, "a Linux desktop")
class Desk(unittest.TestCase):
    """A Linux desktop that is only a dictionary."""

    def setUp(self):
        self.has, self.new, self.freed, self.deaf, self.programs = {}, {}, set(), False, {"gsettings"}
        self.env = {"XDG_CURRENT_DESKTOP": "X-Cinnamon", "XDG_SESSION_TYPE": "x11", "XDG_CONFIG_HOME": str(TMP / "config")}
        for where, name, what in ((core, "run", self.run_it), (hands, "run", self.run_it), (hands, "WIN", False), (hands, "MAC", False), (hands, "tool", lambda n: n if n in self.programs else None)):
            p = unittest.mock.patch.object(where, name, what)
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(lambda: core.save(core.journal().path, []))

    def run_it(self, cmd, *_a, env=None, **_k):
        if cmd[0] == "gsettings":
            place = " ".join(cmd[2:4])
            if place not in self.has:
                return 1, "No such schema"
            if env:         # what it comes with
                return 0, self.new.get(place, "?") + "\n"
            if cmd[1] == "reset":
                self.has[place] = self.new[place]
                self.freed.add(place)
                return 0, ""
            self.freed -= {place} if cmd[1] == "set" else set()
            if cmd[1] == "get":
                return 0, self.has[place] + "\n"
            self.has.update({} if self.deaf else {place: cmd[4]})
            return 0, ""
        place = " ".join(cmd[2:5:2])
        if cmd[5:] == ["-r"]:
            self.has.pop(place)
        elif len(cmd) > 5:
            self.has[place] = cmd[-1]
        return (0, self.has[place]) if place in self.has or cmd[-1] == "-r" else (1, "not there")

    def do(self, what, on, desk=None):
        with unittest.mock.patch.dict(os.environ, {**self.env, **({"XDG_CURRENT_DESKTOP": desk} if desk else {})}):
            for k in ("DISPLAY", "WAYLAND_DISPLAY", "DBUS_SESSION_BUS_ADDRESS"):
                os.environ.pop(k, None)
            os.environ["DBUS_SESSION_BUS_ADDRESS"] = "unix:path=/nowhere/at/all"
            return hands.hands(QUIET, {"what": what, "on": on}) if on is not None else hands._way(what)

    def test_what_was_never_touched_goes_back_to_being_so(self):
        """A value written down that is the one it comes with looks the same, until the desktop changes its mind."""
        mouse, size = A11Y + "keyboard mousekeys-enable", "org.cinnamon.desktop.interface cursor-size"
        self.has, self.new = {mouse: "false", size: "32"}, {mouse: "false", size: "24"}
        self.do("mouse", True)
        self.do("big", True)
        self.assertEqual((self.has[mouse], self.freed), ("true", set()))
        self.assertEqual(core.journal().undo("hands")[1], [])
        self.assertEqual((self.has, self.freed), ({mouse: "false", size: "32"}, {mouse}))

    def test_on_and_off(self):
        before = {A11Y + "keyboard mousekeys-enable": "false", A11Y + "keyboard stickykeys-enable": "false", A11Y + "applications screen-keyboard-enabled": "false",
                  "org.cinnamon.keyboard activation-mode": "'on-demand'", "org.cinnamon.desktop.interface cursor-size": "24"}
        self.has = dict(before)
        for what in hands.WHAT:
            self.assertEqual(self.do(what, True), {"on": True, "key": None})
            self.assertEqual(self.do(what, True)["on"], True)      # twice is as once
        self.assertEqual(self.has, {A11Y + "keyboard mousekeys-enable": "true", A11Y + "keyboard stickykeys-enable": "true", A11Y + "applications screen-keyboard-enabled": "true",
                                    "org.cinnamon.keyboard activation-mode": "'accessible'", "org.cinnamon.desktop.interface cursor-size": "48"})
        self.assertEqual(len(rows()), 5)
        self.do("mouse", False)
        self.assertEqual((self.has[A11Y + "keyboard mousekeys-enable"], len(rows())), ("false", 4))
        done, failed = core.journal().undo("hands")
        self.assertEqual((len(done), failed, self.has), (4, [], before))

    def test_what_the_user_already_had(self):
        self.has = {"org.gnome.desktop.a11y.keyboard stickykeys-enable": "true", "org.gnome.desktop.interface cursor-size": "64"}
        self.assertEqual(self.do("sticky", True, "ubuntu:GNOME")["on"], True)
        self.assertEqual(rows(), [])
        self.do("sticky", False, "ubuntu:GNOME")
        self.do("big", False, "ubuntu:GNOME")
        self.assertEqual(self.has, {"org.gnome.desktop.a11y.keyboard stickykeys-enable": "false", "org.gnome.desktop.interface cursor-size": "24"})
        self.do("sticky", True, "ubuntu:GNOME")
        core.journal().undo("hands")
        self.assertEqual(self.has, {"org.gnome.desktop.a11y.keyboard stickykeys-enable": "true", "org.gnome.desktop.interface cursor-size": "64"})

    def test_it_does_not_say_yes_if_it_was_not_done(self):
        self.has, self.deaf = {"org.mate.accessibility-keyboard mousekeys-enable": "false"}, True
        with unittest.mock.patch.object(hands, "_settled", lambda ctx, what, on, s: hands._way(what)), self.assertRaises(core.Refused) as e:
            self.do("mouse", True, "MATE")
        self.assertEqual((e.exception.key, rows()), ("hd.failed", []))

    def test_xfce(self):
        self.programs = {"xfconf-query"}
        self.has = {"xsettings /Gtk/CursorThemeSize": "32"}
        self.do("mouse", True, "XFCE")
        self.do("big", True, "XFCE")
        self.assertEqual(self.has, {"accessibility /MouseKeys": "true", "xsettings /Gtk/CursorThemeSize": "64"})
        core.journal().undo("hands")
        self.assertEqual(self.has, {"xsettings /Gtk/CursorThemeSize": "32"})

    def test_a_keyboard_of_another_program(self):
        self.programs = set()
        with self.assertRaises(core.Refused) as e:
            self.do("keyboard", True, "sway")
        self.assertEqual((e.exception.key, e.exception.args_), ("hd.install", {"name": "squeekboard"}))
        self.assertEqual(self.do("keyboard", None, "KDE")["name"], "maliit-keyboard")
        self.assertEqual(self.do("keyboard", False, "sway")["on"], False)
        self.programs, alive = {"wvkbd-mobintl"}, []
        with unittest.mock.patch.multiple(hands, _start=lambda cmd: alive.append(cmd[0]), _running=lambda name: list(alive), _stop=lambda name: alive.clear()):
            self.assertEqual(self.do("keyboard", True, "sway"), {"on": True, "key": None})
            start = TMP / "config/autostart/kernice-keyboard.desktop"
            self.assertIn("Exec=wvkbd-mobintl\n", start.read_text())
            self.assertEqual(self.do("keyboard", False, "sway")["on"], False)
            self.assertEqual((alive, start.exists(), rows()), ([], False, []))

    def test_what_is_not_known(self):
        self.programs = set()
        self.assertEqual(self.do("mouse", None, "sway")["can"], None)
        for args in ({}, {"what": "mouse"}, {"what": "x", "on": True}, {"what": ["mouse"], "on": True}, {"what": "mouse", "on": 1}, {"what": "mouse", "on": True}):
            with self.assertRaises(core.Refused) as e, unittest.mock.patch.object(hands, "_way", lambda what: {"can": None, "on": None}):
                hands.hands(QUIET, args)
            self.assertEqual(e.exception.key, "err.unknown")

    @unittest.skipUnless(core.LINUX and shutil.which("Xvfb"), "Xvfb")
    def test_the_x_server(self):
        r, w = os.pipe()
        x = subprocess.Popen(["Xvfb", "-displayfd", str(w), "-screen", "0", "320x240x24", "-nolisten", "tcp", "-noreset"], pass_fds=[w], stderr=subprocess.DEVNULL)
        try:
            os.close(w)
            env = {"DISPLAY": ":" + os.read(r, 9).decode().strip(), "XDG_SESSION_TYPE": "x11", "XDG_CURRENT_DESKTOP": "LXDE"}
            with unittest.mock.patch.dict(os.environ, env):
                os.environ.pop("WAYLAND_DISPLAY", None)
                for what in ("mouse", "sticky"):
                    self.assertIs(hands._xkb(what), False)
                    self.assertEqual(hands.hands(QUIET, {"what": what, "on": True}), {"on": True, "key": "hd.session"})
                    self.assertIs(hands._xkb(what), True)
                self.assertEqual(len(core.journal().undo("hands")[0]), 2)
                self.assertEqual((hands._xkb("mouse"), hands._xkb("sticky")), (False, False))
        finally:
            os.close(r)
            x.terminate()
            x.wait()


class Real(unittest.TestCase):
    def test_looking_changes_nothing(self):
        got = hands.state()
        self.assertEqual(set(got), set(hands.WHAT))
        for way in got.values():
            self.assertIn(way["can"], ("switch", "panel", "install", None))
            self.assertIn(way["on"], (True, False, None))
        self.assertTrue(core.json.dumps(got) and all(k.startswith("hd.") for k in hands.help()))
        self.assertEqual(rows(), [])

    def test_the_numbers_of_windows(self):
        old = [28, 0x8000003E, 80, 3000, 0, 0, 0]
        self.assertEqual(hands._flags("mouse", old, True, 1), [28, 0x3F, 80, 3000, 0, 0, 0])        # with «Num Lock» on: as it comes, 62, plus the 1
        self.assertEqual(hands._flags("mouse", old, True, 0)[1], 0xBF)
        self.assertEqual(hands._flags("mouse", [28, 0xBF, 80, 3000, 0, 0, 0], False, 1)[1], 0xBE)
        self.assertEqual(hands._flags("sticky", [8, 0x1FA], True, 1), [8, 0x1FB])
        self.assertEqual(hands._flags("sticky", [8, 0x101FB], False, 0), [8, 0x1FA])

    @unittest.skipUnless(core.WIN and CI, "Windows in GitHub")
    def test_windows(self):
        import win
        see = lambda: ([hands._system(w)[1] & 0xFFFF for w in ("mouse", "sticky")], [win.get(hands.CURSORS, n) for n in hands.FILES])
        before = see()
        for what in ("mouse", "sticky", "big"):
            self.assertEqual(hands.hands(QUIET, {"what": what, "on": not hands._way(what)["on"]})["key"], None)
        self.assertNotEqual(see(), before)
        self.assertEqual(core.journal().undo("hands")[1], [])
        self.assertEqual(see(), before)


if __name__ == "__main__":
    unittest.main()
