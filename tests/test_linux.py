# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""What each Linux and each Mac says in its own way, with what they really answered. Nothing of the PC is touched."""
import contextlib
import json
import os
import shutil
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
import clean  # noqa: E402
import core  # noqa: E402
import devices  # noqa: E402
import disks  # noqa: E402
import drivers  # noqa: E402
import keep  # noqa: E402
import memory  # noqa: E402
import missing  # noqa: E402
import modes  # noqa: E402
import net  # noqa: E402
import optimize  # noqa: E402
import orphans  # noqa: E402
import parcels  # noqa: E402
import remove  # noqa: E402
import renew  # noqa: E402
import repair  # noqa: E402
import shield  # noqa: E402
import tweaks  # noqa: E402

DNF4 = """Dependencies resolved.
================================================================================
 Package                  Arch     Version                   Repository    Size
================================================================================
Removing:
 git-core                 x86_64   2.52.1-1.el9_9            @appstream    23 M
Removing dependent packages:
 git                      x86_64   2.52.1-1.el9_9            @appstream    56 k
Removing unused dependencies:
 perl-Carp                noarch   1.50-460.el9              @appstream    47 k

Transaction Summary
Remove  3 Packages
Operation aborted.
"""
DNF5 = """Package                     Arch   Version                   Repository      Size
Removing:
 git-core                   x86_64 0:2.98.0-1.fc45           updates     28.8 MiB
Removing dependent packages:
 git                        x86_64 0:2.98.0-1.fc45           updates     58.0 KiB
Removing unused dependencies:
 perl-Carp                  noarch 0:1.54-527.fc45           fedora      46.6 KiB

Transaction Summary:
 Removing:          3 packages

Operation aborted by the user.
"""
ZYPP = """<?xml version='1.0'?><stream><install-summary>
<to-remove>
<solvable type="package" name="git-core" edition="2.55" arch="x86_64"/>
<solvable type="package" name="git" edition="2.55" arch="x86_64"/>
</to-remove></install-summary></stream>"""
NEEDS = "error: Failed dependencies:\n\tgit-core = 2.52.1-1.el9_9 is needed by (installed) git-2.52.1-1.el9_9.x86_64\n"


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


@contextlib.contextmanager
def answers(module, table, calls=None):
    """What the system would answer to each order: {the beginning of the order: (code, text)}. Whatever is not there does not exist."""
    def run(cmd, *_a, **_k):
        if calls is not None:
            calls.append(list(cmd))
        text = " ".join(map(str, cmd))
        best = max((k for k in table if text.startswith(k)), key=len, default=None)
        return table[best] if best is not None else (127, "")
    with mock.patch.object(core, "settled"), mock.patch.object(core, "run", run), mock.patch.object(core, "ok", lambda *a, **k: run(*a, **k)[0] == 0), mock.patch.object(module, "run", run), \
            mock.patch.object(module, "ok", lambda *a, **k: run(*a, **k)[0] == 0, create=True):
        yield


def folders(*there, module=os.path):
    """Only these folders of the system are there."""
    return mock.patch.object(module, "isdir", lambda p, real=os.path.isdir: str(p) in there or real(p) and str(p) != "/run/systemd/system")


class Case(unittest.TestCase):
    def setUp(self):
        for f in ("undo.json", "undo.bak"):
            for at in (core.STATE, core.USER):
                (at / f).unlink(missing_ok=True)


@unittest.skipUnless(core.LINUX, "of Linux")
class Programs(Case):
    """Taking a program out of a Linux with rpm: all that goes with it is seen before, and what is not known is not done."""

    def ask(self, table, tools, admin=True):
        with answers(remove, table), mock.patch.object(remove, "tool", lambda n: n in tools), mock.patch.object(remove, "is_admin", lambda: admin):
            return remove.plan({"id": "rpm:git-core"})

    def test_what_goes_with_it(self):
        rpm = {"rpm -e --test --allmatches git-core": (1, NEEDS), "rpm -e --test --allmatches git-core git": (0, "")}
        for text in (DNF4, DNF5):
            self.assertEqual(self.ask({**rpm, "dnf --setopt=clean_requirements_on_remove=True remove --assumeno git-core": (1, text)}, {"dnf"}), {"with": ["git"], "orphans": ["perl-Carp"]})
        self.assertEqual(self.ask({**rpm, "zypper": (0, ZYPP)}, {"zypper"}), {"with": ["git"], "orphans": []})
        no = {"dnf": (1, "Error: This command has to be run with superuser privileges (under the root user on most systems).")}
        self.assertEqual(self.ask({**rpm, **no}, {"dnf"}, admin=False), {"with": ["git"], "orphans": []})     # rpm tells anybody

    def test_what_is_not_known_is_not_done(self):
        rpm = {"rpm": (0, "")}
        for table, tools, key in (({**rpm, "dnf": (1, "Error: something new")}, {"dnf"}, "err.failed"), ({"rpm": (1, "error: db")}, {"dnf"}, "err.failed"),
                                  ({**rpm, "zypper": (0, ZYPP.replace("<to-remove>", "<to-install><solvable name='x'/></to-install><to-remove>"))}, {"zypper"}, "err.failed"),
                                  ({**rpm, "zypper": (0, ZYPP)}, {"zypper"}, "err.drags")):       # zypper would take another one and rpm knows nothing of it
            with self.assertRaises(core.Refused) as e:
                self.ask(table, tools)
            self.assertEqual(e.exception.key, key)

    def test_perl_can_go_when_it_only_came_with_it(self):
        """Seen in openSUSE: Perl was in the list, so nothing of what came with xterm went."""
        def clean(*names):
            return ZYPP.replace("</to-remove>", "".join(f'<solvable type="package" name="{n}" edition="1"/>' for n in names) + "</to-remove>")
        rpm = {"rpm -e --test --allmatches git-core": (1, NEEDS), "rpm -e --test --allmatches git-core git": (0, ""), "zypper --xmlout -n remove --dry-run git-core": (0, ZYPP)}
        both = "zypper --xmlout -n remove --clean-deps --dry-run git-core"
        self.assertEqual(self.ask({**rpm, both: (0, clean("perl", "libX11-6"))}, {"zypper"}), {"with": ["git"], "orphans": ["libX11-6", "perl"]})
        self.assertEqual(self.ask({**rpm, both: (0, clean("perl", "gnome-shell"))}, {"zypper"}), {"with": ["git"], "orphans": []})

    def test_the_desktop_never_goes_along(self):
        for name in ("gnome-shell", "plasma-desktop", "patterns-gnome-gnome", "patterns-kde-kde", "gdm", "systemd"):
            self.assertTrue(remove.DESKTOP.match(name), name)
        for name in ("gnome-mahjongg", "git", "vlc", "gimp"):
            self.assertFalse(remove.DESKTOP.match(name), name)
        rpm = {"rpm -e --test --allmatches git-core": (1, NEEDS.replace("git-2", "gnome-shell-2")), "rpm -e --test --allmatches git-core gnome-shell": (0, ""), "dnf": (1, DNF4)}
        with self.assertRaises(core.Refused) as e:
            self.ask(rpm, {"dnf"})
        self.assertEqual(e.exception.key, "err.drags")

    def test_a_program_among_the_downloads(self):
        """An AppImage in Downloads: its way in the menu goes, and the file is of its owner, who is told where it is."""
        taken = []
        app = {"id": "file:/home/x/.local/share/applications/a.desktop", "name": "A", "side": "user", "dir": "/home/x/Downloads/A.AppImage"}
        for may, stays, n in ((False, app["dir"], 1), (True, "", 2)):
            taken.clear()
            with mock.patch.object(remove, "find", lambda _i: app), mock.patch.object(remove, "may_take", lambda *_a, _m=may: _m), \
                    mock.patch.object(remove, "quarantine", lambda _n, items, _s: (taken.extend(items), 0, [])):
                self.assertEqual(remove._remove_user(core.Ctx(lambda _e: None), {"id": app["id"]}), {"removed": True, "stays": stays})
            self.assertEqual(len(taken), n)

    def test_old_versions_of_a_program(self):
        text = "Name Version Rev Tracking Publisher Notes\nfirefox 1 10 latest m disabled\nfirefox 2 11 latest m -\nvlc 3 5 latest v disabled\nvlc 4 6 latest v disabled\n"
        with answers(clean, {"snap list --all": (0, text)}), mock.patch.object(clean, "tool", lambda _n: "/usr/bin/snap"):
            self.assertEqual(clean._snaps(), [("firefox", "10")])       # vlc was turned off by its owner

    def test_the_driver_is_for_this_kernel(self):
        have = {"linux-modules-nvidia-595-6.8.0-155-generic", "linux-modules-nvidia-595-generic-hwe-24.04", "linux-modules-nvidia-595-generic"}
        for there, on, want in ((have, {"linux-image-generic-hwe-24.04"}, ["linux-modules-nvidia-595-6.8.0-155-generic", "linux-modules-nvidia-595-generic-hwe-24.04"]),
                                (have, {"linux-image-generic"}, ["linux-modules-nvidia-595-6.8.0-155-generic", "linux-modules-nvidia-595-generic"]),
                                (have - {"linux-modules-nvidia-595-6.8.0-155-generic"}, {"linux-image-generic"}, [])):
            with mock.patch.object(drivers.platform, "release", lambda: "6.8.0-155-generic"), mock.patch.object(drivers, "_exists", there.__contains__), \
                    mock.patch.object(drivers, "_has", on.__contains__), mock.patch.object(drivers, "_release", lambda: "24.04"):
                self.assertEqual(drivers._ready("595"), want)

    def test_a_driver_with_updates_pending(self):
        """The one made for this kernel goes with one version of the driver: with updates pending, it is made here, or it is said what is missing (seen in a real Ubuntu)."""
        p, kernel, held = "nvidia-driver-620-open", "7.0.0-10-generic", "The following packages have unmet dependencies:\n linux-modules-nvidia-620-open : Depends: x (<= 1)\nE: held broken packages.\n"
        made, mine = f"nvidia-dkms-620-open linux-headers-{kernel}", f"linux-modules-nvidia-620-open-{kernel} linux-modules-nvidia-620-open-generic"
        fine, more = f"Inst {p} (620)\n", f"Inst {p} (620)\nInst linux-image-7.0.0-20-generic (7)\n"
        for ready, locked, module, want in (((0, fine), "enabled", 0, mine), ((100, held), "disabled", 0, made), ((0, more), "disabled", 0, made), ((100, held), "enabled", 0, "err.behind"),
                                            ((0, more), "enabled", 0, "err.behind"), ((100, "E: Packages need to be removed but remove is disabled.\n"), "enabled", 0, "err.conflict"), ((0, fine), "disabled", 1, "err.failed")):
            put, journals, came = [], mock.MagicMock(), []

            def run(cmd, *_a, put=put, ready=ready, locked=locked, module=module, came=came, **_k):
                line = " ".join(cmd)
                if "-d" in cmd:
                    came.append(line.split(f"install {p} ")[1])
                    self.assertFalse(journals.return_value.add.called or journals.add.called)      # until it is all here, nothing is touched
                    return 0, ""
                if cmd[0] == "mokutil":
                    return 0, f"SecureBoot {locked}"
                if cmd[0] == "modinfo":
                    return module, ""
                if "-s" in cmd:
                    return ready if "linux-modules" in line else (0, fine)
                if "install" in cmd:
                    put.append(line.split(f"install {p} ")[1])
                return 0, ""
            with mock.patch.object(drivers, "run", run), mock.patch.object(parcels, "run", run), mock.patch.object(drivers, "tool", lambda _n: "x"), mock.patch.object(drivers, "_choices", lambda: {"a": [(p, True, False)]}), \
                    mock.patch.object(drivers, "_exists", lambda _n: True), mock.patch.object(drivers, "_has", lambda n: n in ("linux-image-generic", "linux-headers-generic")), \
                    mock.patch.object(drivers, "_release", lambda: "24.04"), mock.patch.object(drivers.platform, "release", lambda: kernel), mock.patch.object(drivers, "journal", lambda j=journals: j):
                got = drivers._install_linux(mock.MagicMock(), [{"id": p}])
            if want.startswith("err."):
                self.assertEqual([f["key"] for f in got["failed"]], [want])
                self.assertEqual(journals.undo.called, want == "err.failed")
            else:
                self.assertEqual((got["done"], put, came), ([p], [want], [want]))

    def test_a_download_that_does_not_come(self):
        """With a slow internet, what is cut is the download: nothing has been installed, and there is nothing to undo."""
        orders = []

        def run(cmd, *_a, **_k):
            orders.append(cmd)
            return (124, "slow") if "-d" in cmd else (0, "")
        with mock.patch.object(parcels, "run", run), mock.patch.object(parcels, "manager", lambda: "apt-get"), mock.patch.object(parcels, "have", lambda: {"a"}), mock.patch.object(parcels, "journal") as j:
            with self.assertRaises(core.Refused):
                parcels.put(mock.MagicMock(), "k", "g", ["b"])
        self.assertFalse(j.called)
        self.assertEqual([o for o in orders if "install" in o and "-d" not in o], [])

    def test_the_pieces_that_a_part_asked_for(self):
        here = TMP / "firmware"
        here.mkdir()
        (here / "b.bin.zst").write_text("")
        log = "x 0: Direct firmware load for {} failed with error -2\n"
        with mock.patch.object(drivers, "FIRMWARE_AT", str(here)):
            self.assertEqual(drivers._lost(log.format("a.bin") + log.format("b.bin") + log.format("iwlwifi-so-86.ucode")), ["a.bin", "iwlwifi-so-86.ucode"])
            self.assertEqual(drivers._lost(log.format("iwlwifi-so-86.ucode") + "iwlwifi 0000:00:14.3: loaded firmware version 83.e8f84e98.0 so-a0-gf-a0-83.ucode op_mode iwlmvm\n"), [])

    def test_the_one_that_rules(self):
        """An apt-get in a Fedora is one more program."""
        for text, tools, want in (("ID=fedora\n", {"apt-get", "dnf"}, "dnf"), ('ID="opensuse-tumbleweed"\nID_LIKE="opensuse suse"\n', {"apt-get", "zypper"}, "zypper"),
                                  ("ID=linuxmint\nID_LIKE='ubuntu debian'\n", {"apt-get", "dnf"}, "apt-get"), ("ID=almalinux\nID_LIKE=\"rhel centos fedora\"\n", {"dnf"}, "dnf"),
                                  ("ID=manjaro\nID_LIKE=arch\n", {"pacman"}, "pacman"), ("", {"zypper"}, "zypper"), ("ID=fedora\n", {"zypper"}, "zypper"), ("ID=void\n", set(), None)):
            with mock.patch.object(parcels, "read", lambda _p, _t=text: _t), mock.patch.object(parcels, "tool", lambda n, _t=tools: n in _t):
                self.assertEqual(parcels.manager(), want, text)

    def test_the_settings_of_a_package_come_back_as_they_were(self):
        """With their owner and their lock, and never in a file that others can read: some have passwords."""
        text = " /etc/a/secret 0123\n /etc/a/none 0123\n"
        real = {"/etc/a/secret": TMP / "secret"}
        real["/etc/a/secret"].write_text("password=1\n")
        real["/etc/a/secret"].chmod(0o640)
        way = lambda f: str(real.get(f, f))  # noqa: E731
        for code, left in ((0, 1), (1, 0)):
            stat = os.stat(real["/etc/a/secret"])
            with answers(orphans, {"dpkg-query": (0, text), "dpkg --purge": (code, "no")}), mock.patch.object(orphans.os.path, "isfile", lambda f, r=os.path.isfile: r(way(f))), \
                    mock.patch.object(orphans.os.path, "getsize", lambda f, r=os.path.getsize: r(way(f))), mock.patch.object(orphans.os, "stat", lambda f, r=os.stat, **k: r(way(f) if isinstance(f, str) else f, **k)), \
                    mock.patch.object(orphans.core, "raw", lambda f, r=core.raw: r(way(f))), mock.patch.object(orphans.os.path, "lexists", lambda f: f in real):
                done, failed = orphans._purge(["a"])
            self.assertEqual((done, len(failed)), (1 - code, code))
            rows = [r for r in core.journal().rows() if r["kind"] == "conffiles"]
            self.assertEqual(len(rows), left)
            if rows:
                self.assertNotIn("password", json.dumps(core.journal().rows()))
                box = remove._box() / rows[0]["data"]["at"]
                self.assertEqual((box.stat().st_mode & 0o777, len(core.load(box / "kept.json", []))), (0o700, 1))
                put = []
                with mock.patch.object(orphans.core, "put_raw", lambda f, t, m: put.append((f, t, m))), mock.patch.object(orphans.os, "makedirs"), \
                        mock.patch.object(orphans.os, "chown", lambda f, u, g: put.append((f, u, g))), mock.patch.object(orphans.os, "chmod", lambda f, m: put.append((f, m))):
                    self.assertEqual(core.journal().undo("remove")[1], [])
                self.assertEqual([x for x in put if x[0].startswith("/etc")], [("/etc/a/secret", "password=1\n", 0o600), ("/etc/a/secret", stat.st_uid, stat.st_gid), ("/etc/a/secret", 0o640)])
                self.assertFalse(box.exists())

    def test_what_cannot_be_kept_is_not_thrown_away(self):
        d = Path(tempfile.mkdtemp(dir=TMP))
        (d / "big").write_bytes(b"x" * (17 << 20))
        (d / "link").symlink_to("somewhere")
        for name, purged in (("big", 0), ("link", 1)):
            core.save(core.journal().path, [])
            asked, f = [], f"/etc/kernice-none/{name}"
            to = lambda p, f=f, name=name: str(d / name) if p == f else p  # noqa: E731
            path = mock.Mock(wraps=os.path, **{n: (lambda p, g=getattr(os.path, n): g(to(p))) for n in ("islink", "isfile", "lexists", "getsize")})
            with mock.patch.object(orphans, "run", lambda c, *_a, f=f, **_k: asked.append(c) or (0, f" {f} 0123\n" if c[0] == "dpkg-query" else "")), \
                    mock.patch.object(orphans, "os", mock.Mock(wraps=os, path=path, readlink=lambda p: os.readlink(to(p)))):
                done, failed = orphans._purge(["a"])
            self.assertEqual((done, len(failed), sum("--purge" in c for c in asked)), (purged, 1 - purged, purged))
            self.assertEqual([core.load(remove._box() / r["data"]["at"] / "kept.json", [])[0]["link"] for r in core.journal().rows()], ["somewhere"] * purged)

    def test_something_new_with_that_name(self):
        """The program is there again with other settings: they are not written over, and what was kept stays kept."""
        box = remove._box() / "20261229-0badcafe"
        box.mkdir(parents=True)
        core.save(box / "kept.json", [{"at": "/etc/hostname", "text": "kernice-none\n", "mode": 0o644, "own": [0, 0]}])
        with self.assertRaises(core.Refused) as e:
            orphans._settings_back({"at": box.name})
        self.assertEqual((e.exception.key, (box / "kept.json").exists()), ("err.there", True))

    def test_they_expire_like_the_rest(self):
        qid = "20261229-0123abcd"
        (remove._box() / qid).mkdir(parents=True)
        core.journal().add("a", "conffiles", {"at": qid}, "remove")
        remove.expire(0)
        self.assertFalse((remove._box() / qid).exists())
        self.assertEqual(core.journal().rows(), [])


@unittest.skipUnless(core.LINUX, "of Linux")
class Asleep(Case):
    def test_a_program_goes_to_sleep_and_wakes_up(self):
        """A real one, ours: stopped where it was, and whole when it wakes up."""
        p = subprocess.Popen([sys.executable, "-c", "import sys\nfor x in sys.stdin: print(x.strip() * 2, flush=True)"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.addCleanup(lambda: (p.kill(), p.communicate()))

        def say(word):
            p.stdin.write(word + "\n")
            p.stdin.flush()
        say("a")
        self.assertEqual(p.stdout.readline(), "aa\n")
        state = lambda: Path(f"/proc/{p.pid}/stat").read_text().rsplit(")", 1)[1].split()[0]  # noqa: E731
        app = {"name": "Ours", "can": True, "asleep": False, "pids": [p.pid]}
        with mock.patch.object(memory, "apps", lambda *_a: [app]):
            for broken in (False, True):        # and if giving its RAM back fails, whoever stopped it still knows
                with mock.patch.object(memory, "_room", mock.Mock(side_effect=OSError) if broken else lambda: 0):
                    self.assertEqual(memory.sleep(["ours"]), [p.pid])
                end = time.time() + 10             # with the processor full, it stops when its turn comes
                while state() != "T" and time.time() < end:
                    time.sleep(0.01)
                self.assertEqual(state(), "T")
                memory.wake([p.pid])
                say("b")
                self.assertEqual(p.stdout.readline(), "bb\n")
            self.assertEqual(memory.sleep(["another"]), [])


@unittest.skipUnless(core.LINUX, "of Linux")
class Afar(Case):
    """The firewall goes on, and whoever looks after the PC from afar is not left outside."""

    def test_which_doors(self):
        on = "systemctl is-active -q "
        for table, want in (({on + "ssh": (3, ""), on + "sshd": (3, "")}, []),
                            ({on + "ssh": (0, ""), "sshd -T": (0, "port 2222\nport 22\naddressfamily any\n")}, [22, 2222]),
                            ({on + "ssh": (0, ""), "sshd -T": (1, "no hostkeys")}, [22]),
                            ({on + "ssh": (3, ""), on + "ssh.socket": (0, ""), "systemctl show -p Listen ssh.socket": (0, "Listen=0.0.0.0:2022 (Stream)\nListen=[::]:2022 (Stream)\n"), "sshd -T": (0, "port 22\n")}, [2022])):
            with answers(shield, table), folders("/run/systemd/system"):
                self.assertEqual(shield._ssh(), want)
        with answers(shield, {"pgrep -x sshd": (0, "7"), "sshd -T": (0, "port 23\n")}), folders():
            self.assertEqual(shield._ssh(), [23])

    def test_without_its_door_there_is_no_firewall(self):
        rules = TMP / "user.rules"
        rules.write_text("old\n")
        for table, went in (({"ufw allow": (1, "no"), "ufw --force enable": (0, "")}, False), ({"ufw allow": (0, ""), "ufw --force enable": (1, "no")}, False), ({"ufw allow": (0, ""), "ufw --force enable": (0, "")}, True)):
            did = []
            with answers(shield, {"ufw status": (0, "Status: inactive"), "ufw disable": (0, ""), **table}, did), mock.patch.object(shield, "_ssh", lambda: [2222]), mock.patch.object(shield, "RULES", [rules]), \
                    mock.patch.object(shield, "_knobs", dict), mock.patch.object(shield, "tool", lambda _n: "/usr/sbin/ufw"):
                if went:
                    shield._ufw_on("sh.firewall")
                else:
                    self.assertRaises(core.Refused, shield._ufw_on, "sh.firewall")
            self.assertEqual(["ufw", "--force", "enable"] in did, table["ufw allow"][0] == 0)
            self.assertIn(["ufw", "allow", "2222/tcp"], did)
            self.assertEqual(len(core.journal().rows()), went)


class Order(Case):
    def test_two_that_change_the_same_with_orders(self):
        """An order that was given twice over the same thing: undoing the first one leaves the second, and then it goes back to the very beginning."""
        j, did = core.journal(), []
        one, two = j.add("x", "cmd", {"at": "same", "back": ["set", "first"]}, "boost"), j.add("x", "cmd", {"at": "same", "back": ["set", "second"]}, "mode")
        self.assertTrue(one and two)
        with answers(core, {"set": (0, "")}, did):
            self.assertEqual(j.undo("boost"), (["x"], []))
            self.assertEqual(did, [])           # what rules now is of another one
            self.assertEqual(j.undo("mode"), (["x"], []))
        self.assertEqual(did, [["set", "first"]])


@unittest.skipUnless(core.LINUX, "of Linux")
class Pieces(Case):
    def test_the_checker_says_how_it_went(self):
        """The same number means «mended» in one and «I could not» in another."""
        for fs, code, key in (("ext4", 1, None), ("ext4", 4, "err.failed"), ("vfat", 1, None), ("vfat", 2, "err.failed"), ("xfs", 0, None), ("xfs", 1, "err.failed"), ("xfs", 2, "err.halfway"), ("f2fs", 1, "err.failed"), ("exfat", 1, None)):
            p = {"id": "sdz9", "fs": fs, "at": "", "label": "Z"}
            with answers(disks, {"": (code, "")}), mock.patch.object(disks, "part", lambda _i, _p=p: ({}, _p)), mock.patch.object(disks, "_fits", lambda *_a: None), \
                    mock.patch.object(disks, "method", lambda *_a: "live"), mock.patch.object(disks, "tool", lambda _n: "/sbin/x"):
                if key:
                    with self.assertRaises(core.Refused) as e:
                        disks.repair(core.Ctx(lambda _e: None), {"part": "sdz9"})
                    self.assertEqual(e.exception.key, key, (fs, code))
                else:
                    self.assertTrue(disks.repair(core.Ctx(lambda _e: None), {"part": "sdz9"})["fixed"])

    def test_a_check_for_the_next_start(self):
        says = "Mount count:              7\nMaximum mount count:      {}\nBlock size:               4096\n"
        for old, want in (("-1", ["-c", "30", "-C", "60"]), ("40", ["-c", "40", "-C", "80"])):
            did, p = [], {"id": "sdz9", "fs": "ext4", "at": "/nowhere", "label": "Z"}
            with answers(disks, {"dumpe2fs -h /dev/sdz9": (0, says.format(old)), "tune2fs": (0, "")}, did), mock.patch.object(disks, "part", lambda _i, _p=p: ({}, _p)), mock.patch.object(disks, "_fits", lambda *_a: None), \
                    mock.patch.object(disks, "method", lambda *_a: "boot"), mock.patch.object(disks, "_waits", lambda _i: None), mock.patch.object(disks, "set_file"):
                self.assertEqual(disks.repair(core.Ctx(lambda _e: None), {"part": "sdz9"}), {"boot": True})
                self.assertEqual(did[-1], ["tune2fs", *want, "/dev/sdz9"])
                core.journal().undo("disk")
            self.assertEqual(did[-1], ["tune2fs", "-c", old, "-C", "7", "/dev/sdz9"])

    def test_nobody_says_it_is_well_without_looking(self):
        ctx = core.Ctx(lambda _e: None)

        def disk(fs, at, mac=False):
            return mock.patch.multiple(disks, part=lambda _i: ({"state": "ok"}, {"id": "sdz9", "at": at, "label": "", "fs": fs}), MAC=mac, LINUX=not mac, WIN=False)
        for fs, at, table, key in (("xfs", "/", {}, "err.inuse"), ("vfat", "/boot/efi", {}, "err.inuse"), ("ext4", "/", {}, "err.nofs"), ("ext4", "/", {"dumpe2fs": (1, "no permission")}, "err.nofs")):
            with self.subTest(fs=fs, at=at), disk(fs, at), answers(disks, table), self.assertRaises(core.Refused) as e:
                disks.check(ctx, {"part": "sdz9"})
            self.assertEqual(e.exception.key, key)
        for text, fine in (("Filesystem state:         clean\n", True), ("Filesystem state:         clean with errors\n", False), ("Filesystem state:         clean\nFS Error count:           3\n", False)):
            with disk("ext4", "/"), answers(disks, {"dumpe2fs": (0, text)}):
                self.assertEqual(disks.check(ctx, {"part": "sdz9"})["clean"], fine)
        for code, text, key in ((3, "Error summary: csum=2\n  Uncorrectable: 2", "err.failed"), (0, "uncorrectable errors: 1", "err.failed"), (0, "Error summary: no errors found", None)):
            with self.subTest(text=text), disk("btrfs", "/"), answers(disks, {"btrfs scrub": (code, text)}):
                try:
                    self.assertEqual((disks.repair(ctx, {"part": "sdz9"})["fixed"], key), (True, None))
                except core.Refused as e:
                    self.assertEqual(e.key, key)
        with disk("APFS", "/", True), answers(disks, {"diskutil verifyVolume /": (8, "The volume is corrupt")}), self.assertRaises(core.Refused) as e:
            disks.repair(ctx, {"part": "disk1s1"})
        self.assertEqual(e.exception.key, "err.macdisk")
        with disk("APFS", "/", True), answers(disks, {"diskutil verifyVolume /": (0, "appears to be OK")}):
            self.assertFalse(disks.repair(ctx, {"part": "disk1s1"})["fixed"])      # nothing to repair: «all in order», not «repaired»

    def test_the_list_of_disks(self):
        text = "# UUID=a / ext4 defaults 0 0\nUUID=a /  ext4\tdefaults 0  0\nLABEL=b /mnt/My\\040Disk ext4 defaults\nUUID=c /c ext4 defaults 0 2 # mine\nUUID=d /d ext4 defaults 0 #0\nUUID=e /e ext4 defaults 0"
        rows = text.split("\n")
        for at, n, line in (("/", 1, "UUID=a /  ext4\tdefaults 0  1"), ("/mnt/My Disk", 2, rows[2] + " 0 2"), ("/c", 3, rows[3]), ("/d", 4, rows[4]), ("/e", 5, rows[5] + " 2"), ("/none", 0, rows[0])):
            self.assertEqual(disks.looked_at(text, at).split("\n"), [*rows[:n], line, *rows[n + 1:]])

    def test_names_with_spaces(self):
        for said, name in ((r"My\040Disk", "My Disk"), (r"My\x20Disk", "My Disk"), (r"a\011b\134c", "a\tb\\c"), (r"\xc3\xb1", "ñ"), ("plain", "plain"), (r"C:\new", r"C:\new")):
            self.assertEqual(core.unescaped(said), name)
        text = "LABEL=My\\040Disk /a ext4 defaults 0 2\nUUID=ABCD-12 /b vfat defaults 0 2\nLABEL=Gone /c ext4 defaults 0 2\n"
        here = {"/dev/disk/by-label": [r"My\x20Disk"], "/dev/disk/by-uuid": ["abcd-12"]}
        with mock.patch.object(missing.os.path, "isdir", lambda p: p in here), mock.patch.object(missing.os, "listdir", here.__getitem__):
            self.assertEqual(missing._fstab(text), [(2, "/c")])

    def test_a_service_that_others_call(self):
        """The one that makes the list of files: programs start it, so it is covered, and its own way of starting is not touched."""
        did = []
        with answers(tweaks, {"systemctl --user is-enabled": (0, "static"), "systemctl --user is-active": (0, "active"), "systemctl --user": (0, "")}, did), \
                mock.patch.object(tweaks, "unit_state", lambda *_a: ("static", True)):
            tweaks.unit_off("index", "x.service", True, mask=True)
            self.assertEqual(did, [["systemctl", "--user", "mask", "--now", "x.service"]])
            row = core.journal().rows()[0]
            self.assertTrue(row["data"]["mask"])
            for says, changed in (("masked", False), ("static", True), ("enabled", True)):
                with answers(keep, {"systemctl --user is-enabled": (1, says)}):
                    self.assertEqual(keep.differs(row), changed, says)
            did.clear()
            self.assertEqual(core.journal().undo("boost")[1], [])
        self.assertEqual(did[0], ["systemctl", "--user", "unmask", "x.service"])
        self.assertNotIn(["systemctl", "--user", "enable", "x.service"], did)

    def test_only_the_desktop_in_use(self):
        for desk, want in (("ubuntu:GNOME", ["org.gnome.desktop.interface"]), ("X-Cinnamon", ["org.cinnamon", "org.cinnamon.desktop.interface"]), ("MATE", ["org.mate.interface"]), ("KDE", []), ("", [])):
            with mock.patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": desk}):
                self.assertEqual([s for s, _ in tweaks._effects()], want)

    def test_the_window_manager_hears_of_it(self):
        for text, loud in (("  --notify  tell", True), ("  --delete", False)):
            did = []
            with answers(modes, {"kwriteconfig6 --help": (0, text), "kreadconfig6": (0, "false\n"), "": (0, "")}, did):
                self.assertTrue(modes._kde("kwriteconfig6", ("NightColor", "Active", "true")))
                put = next(c for c in did if c[-1] == "true")
                self.assertEqual("--notify" in put, loud)
                tell = [c for c in did if c[0] == "busctl"]
                self.assertEqual([c[-9:] for c in tell], [] if loud else [["NightColor", "1", "6", *(str(b) for b in b"Active")]])
                did.clear()
                core.journal().undo("mode")
            self.assertEqual([c[0] for c in did], ["kwriteconfig6"] + ["busctl"] * (not loud))
            self.assertEqual(did[0][-1], "false")

    def test_the_wifi_that_does_not_sleep(self):
        for says, code, left in (("Power save: on", 1, 0), ("Power save: off", 0, 0), ("command failed: Operation not supported (-95)", 0, 0), ("Power save: on", 0, 1)):
            with answers(net, {"iw dev wlan0 get": (0, says), "iw dev wlan0 set": (code, ""), "nmcli": (0, "")}), mock.patch.object(net, "_nm", lambda _a: "u-1"), mock.patch.object(net, "_nm_get", lambda *_a: "0"):
                self.assertEqual(net._wifi_awake({"dev": "wlan0"}), bool(left))
            self.assertEqual(len(core.journal().rows()), left)

    def test_power_cuts_without_the_old_list(self):
        """Newer systems have no «last»: the log says which start ended with nothing."""
        now = int(time.time() * 1e6)
        boot = lambda n, b, end: {"index": n, "boot_id": b, "first_entry": end - 9_000_000, "last_entry": end}  # noqa: E731
        boots = [boot(-3, "a", now - 300_000_000), boot(-2, "b", now - 200_000_000), boot(-1, "c", now - 100_000_000), boot(0, "d", now)]
        ends = [{"_BOOT_ID": "a", "__REALTIME_TIMESTAMP": str(now - 300_000_000)}, {"_BOOT_ID": "b", "__REALTIME_TIMESTAMP": str(now - 208_000_000)}, {"_BOOT_ID": "c", "__REALTIME_TIMESTAMP": str(now - 100_000_000)}]
        for rows, n in ((ends, 1), ([], 0)):        # with none, what happens is that it cannot be read
            with answers(repair, {"journalctl --list-boots": (0, json.dumps(boots)), "journalctl MESSAGE_ID": (0, "\n".join(map(json.dumps, rows)))}):
                self.assertEqual(len(repair._cuts()), n)
        with answers(repair, {"journalctl": (1, "No journal files were found.")}):
            self.assertEqual(repair._cuts(), [])


class Whole(Case):
    """Which packages no longer are as they came, so that only those are put again."""

    def test_debian(self):
        said = """??5??????   /usr/bin/ls
missing     /usr/lib/x86_64-linux-gnu/libz.so.1 (Permission denied)
??5?????? c /etc/bash.bashrc
missing     /usr/share/doc/tar/README
??5??????   /usr/bin/two words
dpkg: warning: something else
"""
        owners = {"/usr/bin/ls": "diversion by dash from: /bin/sh\ncoreutils: /usr/bin/ls\n", "/usr/lib/x86_64-linux-gnu/libz.so.1": "zlib1g:i386, zlib1g:amd64: /usr/lib/x86_64-linux-gnu/libz.so.1\n",
                  "/usr/bin/two words": "dpkg-query: no path found matching pattern /usr/bin/two words\n"}
        with mock.patch.object(renew, "run", lambda cmd, *a, **k: (1, said) if cmd[1] == "--verify" else (0, owners[cmd[2]])):
            self.assertEqual(renew._changed_debian(core.Ctx(lambda e: None)), ["coreutils", "zlib1g:amd64", "zlib1g:i386"])

    def test_fedora(self):
        said = "S.5....T.    /usr/bin/ls\n.......T.    /usr/bin/cat\nmissing     /usr/bin/tar\nmissing   d /usr/share/doc/tar/README\n.M.......  c /etc/hosts\n"
        owners = {"/usr/bin/ls": "coreutils", "/usr/bin/tar": "tar"}
        with mock.patch.object(renew, "run", lambda cmd, *a, **k: (1, said) if cmd[1] == "-Va" else (0, owners[cmd[-1]])):
            self.assertEqual(renew._changed_rpm(core.Ctx(lambda e: None)), ["coreutils", "tar"])

    def test_done_is_what_the_files_say(self):
        """apt ends with 0 when it could not bring a piece again: it only says so in passing."""
        for system, bring in (("dpkg", ["apt-get", 0]), ("dpkg", ["apt-get", 100]), ("rpm", ["dnf", 0]), ("rpm", ["dnf", 1])):
            for mended, gives in ((("curl", "tar"), {"pieces": 2, "left": []}), (("tar",), {"pieces": 1, "left": ["curl"]}), ((), {"pieces": 0, "left": ["curl", "tar"]})):
                orders, broken = [], {"curl", "tar"}

                def runs(cmd, *_a, orders=orders, broken=broken, bring=bring, mended=mended, **_k):
                    if cmd[0] == bring[0] and "update" not in cmd:
                        broken -= set(mended) & set(cmd)
                        orders.append(cmd)
                        return bring[1], "said"
                    if "--verify" in cmd or cmd[1] in ("-Va", "-V"):
                        asked = set(cmd) & {"curl", "tar"} or broken
                        return 1, "".join(f"{'??5??????' if cmd[0] == 'dpkg' else 'S.5....T.'}   /usr/bin/{p}\n" for p in sorted(broken & asked))
                    name = cmd[-1].rsplit("/", 1)[-1]
                    return 0, f"{name}: {cmd[-1]}\n" if cmd[0] == "dpkg" else name
                with self.subTest(system=system, bring=bring, mended=mended), mock.patch.object(renew, "run", runs), mock.patch.object(renew, "tool", lambda n, bring=bring, system=system: n in (system, bring[0])):
                    if bring[1] and not mended:
                        with self.assertRaises(core.Refused):
                            renew._pieces_linux(core.Ctx(lambda e: None))
                    else:
                        self.assertEqual(renew._pieces_linux(core.Ctx(lambda e: None)), gives)
                    self.assertTrue(orders)


class Button(Case):
    def test_what_it_would_do(self):
        """Only what is good for any PC, what is left over and what is heavy at the start; never what is needed."""
        def one(i, **more):
            return {"id": i, "on": False, "advised": False, "level": 1, "restart": False, "size": 5, "needed": False, "ram": 0, "name": i, **more}
        with mock.patch.object(optimize.tweaks, "listing", lambda: [one("yes", advised=True), one("done", advised=True, on=True), one("most", level=2, restart=True), one("hand", level=3)]), \
                mock.patch.object(optimize.clean, "listing", lambda: [one("cache", advised=True), one("photos")]), \
                mock.patch.object(optimize.startup, "listing", lambda: [one("heavy", on=True, ram=90 << 20), one("driver", on=True, ram=90 << 20, needed=True), one("light", on=True, ram=1 << 20), one("off", ram=90 << 20)]):
            few, all_ = optimize.plan(), optimize.plan(True)
        self.assertEqual((few["boost"], few["clean"], few["size"], [x["id"] for x in few["startup"]], few["restart"]), (["yes"], ["cache"], 5, ["heavy"], False))
        self.assertEqual((all_["boost"], all_["restart"]), (["yes", "most"], True))


class Lacks(Case):
    def test_a_program_of_linux(self):
        """What it asks for, less what this Linux has, what is in the folder it says and what is of the system itself."""
        at = Path(tempfile.mkdtemp(dir=TMP))
        (at / "lib").mkdir()
        (at / "lib/libown.so.2").write_bytes(b"")
        with mock.patch.object(missing, "WIN", False), mock.patch.object(missing, "needs_elf", lambda p: (64, ["libc.so.6", "libown.so.2", "libgone.so.9", "linux-vdso.so.1", "ld-linux-x86-64.so.2"], ["$ORIGIN/lib"])), \
                mock.patch.object(missing, "run", lambda *a, **k: (0, "2 libs found\n\tlibc.so.6 (libc6,x86-64) => /lib/x86_64-linux-gnu/libc.so.6\n")):
            self.assertEqual(missing.lacking(str(at / "program")), (64, ["libgone.so.9"]))
        with mock.patch.object(missing, "WIN", False), mock.patch.object(missing, "needs_elf", lambda p: (64, ["libgone.so.9"], [])), mock.patch.object(missing, "run", lambda *a, **k: (127, "")):
            self.assertEqual(missing.lacking(str(at / "program")), (64, []))       # it cannot be known: nothing is said


class Mac(Case):
    """What a Mac answered in GitHub, and what its papers say it answers with more things connected."""

    def look(self, kind, text):
        with answers(devices, {"system_profiler": (0, text)}), mock.patch.object(devices, "MAC", True), mock.patch.object(devices, "WIN", False):
            return [f["k"] if "k" in f else f for f in devices._mac(kind)]

    def test_bluetooth_and_camera(self):
        blue = '{"SPBluetoothDataType":[{"controller_properties":{"controller_state":"%s"}}]}'
        on, off, none, broken = (len(self.look("bluetooth", t)) for t in (blue % "attrib_on", blue % "attrib_off", '{"SPBluetoothDataType":[]}', "error"))
        self.assertEqual((on, off, none, broken), (0, 1, 1, 0))
        self.assertEqual([len(self.look("camera", t)) for t in ('{"SPCameraDataType":[]}', '{"SPCameraDataType":[{"_name":"FaceTime"}]}', "")], [1, 0, 0])

    def test_disks_that_are_dying(self):
        text = json.dumps({"SPSerialATADataType": [{"_name": "Generic AHCI Controller", "_items": [{"_name": "x", "device_model": "ONE  ", "smart_status": "Verified"}]}],
                           "SPNVMeDataType": [{"_items": [{"_name": "TWO", "smart_status": "Failing"}]}]})
        with answers(repair, {"system_profiler": (0, text)}), mock.patch.object(repair, "MAC", True), mock.patch.object(repair, "LINUX", False), mock.patch.object(repair, "WIN", False):
            self.assertEqual(sorted((d["name"], d["bad"]) for d in repair.disks()), [("ONE", False), ("TWO", True)])


class Dying(Case):
    """The disks of the new kind (NVMe) say it in words. Being hot now is not being about to die."""

    def test_words(self):
        for words, bad in ((["degraded"], True), (["temperature"], False), (["spare", "temperature"], True), ([], False)):
            u = "org.freedesktop.UDisks2."
            said = {"Model": {"data": "FAST"}}, {"SmartUpdated": {"data": 1}, "SmartCriticalWarning": {"data": words}, "SmartPowerOnHours": {"data": 7}, "SmartTemperature": {"data": 300}}
            text = json.dumps({"data": [{"/d": {u + "Drive": said[0], u + "NVMe.Controller": said[1]}, "/b": {u + "Block": {"Device": {"data": [*b"/dev/nvme0n1", 0]}, "Drive": {"data": "/d"}}}}]})
            for m in (repair, disks):
                with answers(m, {"busctl": (0, text)}), mock.patch.object(m, "LINUX", True), mock.patch.object(m, "MAC", False), mock.patch.object(m, "WIN", False), mock.patch.object(m, "tool", lambda n: n):
                    got = repair.disks()[0]["bad"] if m is repair else disks._udisks()["nvme0n1"]["failing"]
                    self.assertEqual(got, bad, (m.__name__, words))

    def test_which_file_was_there(self):
        """The system writes two bars before the name when the file is at the top of the disk: the way that is shown has one."""
        def said(order, *_a, **_k):
            text = " ".join(map(str, order))
            return 0, "Block size:               4096\n" if "dumpe2fs" in text else "Block\tInode number\n47107\t17\n" if "icheck" in text else "Inode\tPathname\n17\t//photo 05\n17\t/more/photo\n", ""
        d = {"id": "sdz", "parts": [{"id": "sdz1", "at": "/mnt/w", "fs": "ext4", "size": 300 << 20}]}
        with mock.patch.multiple(disks, LINUX=True, WIN=False, MAC=False, run=said, tool=lambda n: n, _num=lambda _p: 2048):
            self.assertEqual(disks.owners(d, [(2048 + 47107 * 8) * 512]), ["/mnt/w/more/photo", "/mnt/w/photo 05"])
            d["parts"][0]["at"] = "/"
            self.assertEqual(disks.owners(d, [(2048 + 47107 * 8) * 512]), ["/more/photo", "/photo 05"])



if __name__ == "__main__":
    unittest.main()
