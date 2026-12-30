# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""What is done in Windows, with a Windows made up: the settings are a table and the orders are only written down. It can run in any system."""
import contextlib
import importlib.util
import ntpath
import os
import shutil
import socket
import sys
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from unittest import mock

TMP = Path(os.path.realpath(tempfile.mkdtemp(prefix="kernice-")))
os.environ["KERNICE_STATE"] = str(TMP / "state")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
import battery  # noqa: E402
import box  # noqa: E402
import clock  # noqa: E402
import core  # noqa: E402
import debloat  # noqa: E402
import devices  # noqa: E402
import disks  # noqa: E402
import drivers  # noqa: E402
import memory  # noqa: E402
import missing  # noqa: E402
import net  # noqa: E402
import offline  # noqa: E402
import orphans  # noqa: E402
import remove  # noqa: E402
import renew  # noqa: E402
import repair  # noqa: E402
import server  # noqa: E402
import shield  # noqa: E402
import stuck  # noqa: E402
import wall  # noqa: E402


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


class Win(types.ModuleType):
    """The settings of a Windows that does not exist: {path: {name: value}}"""
    SZ, DWORD, SERVICES = 1, 4, r"HKLM\SYSTEM\CurrentControlSet\Services"

    def __init__(self):
        super().__init__("win")
        self.table, self.sid = {}, "S-1-5-21-1-2-3-1001"

    def get(self, path, name, default=None):
        return self.table.get(path, {}).get(name, default)

    def put(self, path, name, value, _kind):
        self.table.setdefault(path, {})[name] = value

    def set_reg(self, key, path, name, value, kind=4, group="boost"):
        core.journal().add(key, "reg", {"at": f"{path}|{name}", "old": self.get(path, name), "new": value}, group)
        self.put(path, name, value, kind)

    def values(self, path, _view=0):
        return dict(self.table.get(path, {}))

    def subkeys(self, path, _view=0):
        return [k[len(path) + 1:] for k in self.table if k.startswith(path + "\\") and "\\" not in k[len(path) + 1:]]

    def desktop(self):
        return self.sid

    def flush(self):
        pass

    def processes(self):
        return [(os.getpid(), 1, "python.exe", "", 0, 1), (4242, 1, "pythonw.exe", "", 0, 1)]


class Case:
    """Puts a module in Windows. What it asks PowerShell and the system for is answered by `say` and written in `asked`."""

    def setUp(self):
        shutil.rmtree(TMP / "state", ignore_errors=True)
        self.win, self.asked, self.answers = Win(), [], []
        self.swap(sys.modules, "win", self.win, item=True)

    def swap(self, what, name, value, item=False):
        p = mock.patch.dict(what, {name: value}) if item else mock.patch.object(what, name, value, create=True)
        p.start()
        self.addCleanup(p.stop)

    def windows(self, *mods):
        for m in mods:
            for name, value in (("WIN", True), ("LINUX", False), ("MAC", False), ("win", self.win), ("ps", self.ps), ("psj", self.psj), ("run", self.run_)):
                if name in ("WIN", "win", "ps", "psj", "run") or hasattr(m, name):
                    self.swap(m, name, value)

    def when(self, part, answer):
        """What is said to an order that carries that text. A list is said one by one, and the last one from then on."""
        self.answers.insert(0, (part, answer))

    def say(self, text, plain):
        self.asked.append(text)
        for part, answer in self.answers:
            if part in text:
                if isinstance(answer, tuple) and isinstance(answer[0], tuple):
                    now, rest = answer[0], answer[1:]
                    if rest:
                        self.answers[self.answers.index((part, answer))] = (part, rest)
                    return now
                return answer
        return plain

    def ps(self, script, _timeout=0, **a):
        return self.say(f"{script} {a}", (0, ""))

    def psj(self, script, _timeout=0, **a):
        got = self.say(f"{script} {a}", [])
        return got if isinstance(got, list) else []

    def run_(self, cmd, *_a, **_k):
        return self.say(" ".join(map(str, cmd)), (0, ""))

    def notes(self):
        return core.journal().all()

    def refused(self, key, f, *a):
        with self.assertRaises(core.Refused) as e:
            f(*a)
        self.assertEqual(e.exception.key, key)


CTX = types.SimpleNamespace(say=lambda *_a, **_k: None, bar=lambda *_a: None, line=lambda *_a: None, raw=lambda *_a: None, stop=threading.Event())


class Shield(Case, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.windows(shield)
        self.swap(shield, "_from_afar", lambda: False)
        self.swap(shield.time, "sleep", lambda _s: None)
        self.swap(shield, "engine", lambda: {"can": True, "name": "Microsoft Defender"})

    def test_a_defender_that_is_busy_is_asked_again(self):
        self.when("Set-MpPreference", ((1, "busy"), (1, "busy"), (0, "")))
        self.assertEqual(shield._fix_root(CTX, {"ids": ["junk"]}), {"done": ["junk"], "failed": []})
        self.assertEqual([n["kind"] for n in self.notes()], ["mp"])

    def test_what_defender_does_not_take_is_said_and_not_written_down(self):
        self.when("Set-MpPreference", (1, "0x800106ba"))
        out = shield._fix_root(CTX, {"ids": ["ransom"]})
        self.assertEqual((out["done"], out["failed"][0]["id"], out["failed"][0]["a"]), ([], "ransom", {"why": "0x800106ba"}))
        self.assertEqual(self.notes(), [])
        with self.assertRaises(OSError):
            shield._mp({"at": "ransom", "old": 0})

    def test_the_door_from_afar_is_not_closed_from_afar(self):
        shield._from_afar = lambda: True
        self.assertEqual(shield._fix_root(CTX, {"ids": ["desk"]})["failed"][0]["key"], "err.remote")
        self.assertEqual(self.win.table, {})

    def test_a_stricter_warning_of_downloads_is_not_lowered(self):
        k = r"HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer"
        for before, after in (("RequireAdmin", "RequireAdmin"), ("Off", "Warn")):
            self.win.table = {k: {"SmartScreenEnabled": before}}
            shield._fix_root(CTX, {"ids": ["smart"]})
            self.assertEqual(self.win.get(k, "SmartScreenEnabled"), after)

    def test_the_warning_of_the_person_too(self):
        k = r"HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\AppHost"
        self.win.table = {k: {"EnableWebContentEvaluation": 0}}
        shield._fix_user(CTX, {"ids": ["smart"]})
        self.assertEqual(self.win.get(k, "EnableWebContentEvaluation"), 1)

    def test_a_look_that_did_not_happen_is_not_clean(self):
        self.when("Start-MpScan", (1, "0x80508023"))
        self.refused("err.failed", shield._scan_root, CTX, {"how": "quick"})
        self.when("Start-MpScan", (0, ""))
        self.assertTrue(shield._scan_root(CTX, {"how": "quick"})["clean"])

    def test_an_engine_that_is_starting_is_asked_again(self):
        """Right after a new list of viruses it does not answer for a while."""
        ctx = mock.Mock()
        ctx.stop.wait.return_value = False
        self.when("Start-MpScan", ((1, "HRESULT 0x800106ba"), (1, "HRESULT 0x800106BA"), (0, "")))
        self.assertTrue(shield._scan_root(ctx, {"how": "quick"})["clean"])
        self.when("Start-MpScan", (1, "HRESULT 0x800106ba"))
        self.refused("err.failed", shield._scan_root, ctx, {"how": "quick"})
        self.assertEqual(ctx.stop.wait.call_count, 2 + 8)

    def test_an_engine_that_closes_while_it_renews_is_asked_again(self):
        ctx = mock.Mock()
        ctx.stop.wait.return_value = False
        self.when("Update-MpSignature", ((1, "HRESULT 0x800706be,Update-MpSignature"), (0, "")))
        self.assertEqual(shield._fix_root(ctx, {"ids": ["engine"]}), {"done": ["engine"], "failed": []})
        self.when("Update-MpSignature", (1, "HRESULT 0x80070652,Update-MpSignature"))      # Windows is installing something else
        self.assertEqual(shield._fix_root(ctx, {"ids": ["engine"]})["failed"], [{"id": "engine", "key": "err.busy", "a": {}}])
        self.assertEqual(ctx.stop.wait.call_count, 1 + 30)
        ctx.stop.wait.reset_mock()
        self.when("Update-MpSignature", (1, "0x80072ee7"))        # without internet there is nothing to wait for
        self.assertEqual([f["id"] for f in shield._fix_root(ctx, {"ids": ["engine"]})["failed"]], ["engine"])
        self.assertEqual(ctx.stop.wait.call_count, 0)

    def test_where_the_antivirus_must_not_look(self):
        """Whole disks and the places where everything lands are told; the folder of a game or of a developer is not."""
        wide = ["C:\\", "d:\\*", "C:/Windows", r"C:\Windows\System32", r"C:\Users", r"C:\Users\ana", r"C:\Users\ana\Downloads\\", r"C:\Users\*\AppData\Local\Temp", r"C:\ProgramData"]
        narrow = [r"D:\Games", r"C:\Users\ana\code\app", r"C:\Program Files\Zorb", r"C:\ProgramData\Zorb", r"C:\Windows\Temp\zorb.log", r"C:\Windows\SoftwareDistribution"]
        self.assertEqual(shield.blind(wide + narrow, [".exe", "log", "*.ps1"]), [*wide, ".exe", "*.ps1"])

    def test_that_order_is_taken_away_and_can_come_back(self):
        self.when("ExclusionExtension", [{"P": ["C:\\", "D:\\Games"], "K": [None]}])
        self.when("Start-MpScan", (0, ""))
        self.assertEqual(shield._scan_root(CTX, {"how": "quick"})["blind"], ["C:\\"])
        self.assertEqual(shield._fix_root(CTX, {"ids": ["blind"]}), {"done": ["blind"], "failed": []})
        self.assertTrue(any("Remove-MpPreference -ExclusionPath" in x and "C:" in x for x in self.asked))
        self.assertEqual([(r["kind"], r["data"]["at"]) for r in self.notes()], [("blind", "C:\\")])
        self.assertEqual(core.journal().undo("shield")[1], [])
        self.assertTrue(any("Add-MpPreference -ExclusionPath" in x for x in self.asked))

    def test_if_windows_does_not_let_nothing_is_noted(self):
        self.when("ExclusionExtension", [{"P": ["C:\\"], "K": []}])
        self.when("Remove-MpPreference", (1, "0x800106ba"))
        self.assertEqual(shield._fix_root(CTX, {"ids": ["blind"]})["failed"][0]["key"], "err.failed")
        self.assertEqual(self.notes(), [])


class NoEngine(Case, unittest.TestCase):
    """A Linux whose shops do not carry the antivirus."""

    def test_it_is_said_in_plain_words(self):
        self.swap(shield, "LINUX", True)
        self.swap(shield.parcels, "manager", lambda: "dnf")
        for why, key in (("Error: Unable to find a match: clamav clamav-update", "err.notcarried"), ("No space left on device", "err.failed")):
            self.swap(shield.parcels, "put", mock.Mock(side_effect=core.Refused("err.failed", why=why)))
            out = shield._fix_root(CTX, {"ids": ["noengine"]})
            self.assertEqual((out["done"], out["failed"][0]["key"]), ([], key))


class Wall(Case, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.windows(wall)
        self.at = TMP / "wall" / "Suite" / "app"
        self.at.mkdir(parents=True, exist_ok=True)
        for n in ("one.exe", "help.exe", "two.exe"):
            (self.at / n).touch()
        self.shut = {}
        self.swap(core, "PROGRAMS", Path("C:/Program Files"))
        self.swap(wall, "_closed", lambda: self.shut)
        self.swap(wall, "_doorways", lambda: [("One", str(self.at / "one.exe")), ("Two", str(self.at / "two.exe"))])

    def test_another_program_of_the_same_folder_keeps_its_internet(self):
        one, two = str(self.at / "one.exe"), str(self.at / "two.exe")
        self.assertEqual(sorted(map(os.path.basename, wall._family(one, [one, two]))), ["help.exe", "one.exe"])

    def test_a_folder_of_a_bit_of_everything(self):
        d = TMP / "wall" / "Downloads"
        d.mkdir(exist_ok=True)
        for n in ("a.exe", "b.exe"):
            (d / n).touch()
        self.assertEqual(wall._family(str(d / "a.exe")), [str(d / "a.exe")])

    def test_what_was_closed_as_a_helper_can_be_opened(self):
        core.journal().add("wall:One", "wall", {"at": f"exe:{self.at / 'one.exe'}", "label": "Kernice: One 1"}, "wall")
        self.shut[os.path.normcase(str(self.at / "help.exe"))] = "Kernice: One 1"
        self.swap(core, "UNDO", {**core.UNDO, "wall": lambda _d: None})
        self.assertEqual(wall._root(CTX, {"on": True, "id": f"exe:{self.at / 'help.exe'}"}), {"on": True})
        self.assertEqual(self.notes(), [])
        self.refused("err.unknown", wall._root, CTX, {"on": True, "id": f"exe:{self.at / 'two.exe'}"})


class Battery(Case, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.windows(battery)
        self.swap(battery, "maker", lambda: "ASUSTeK COMPUTER INC.")
        self.when("DSTS", [{"device_status": 0x10000}])      # it never says which limit it has

    def test_an_asus_that_takes_it_and_does_not_tell(self):
        self.when("DEVS", [{"device_status": 1, "PSComputerName": None}])
        self.assertEqual(battery._windows_set(80), 80)
        self.assertEqual(len(self.notes()), 1)

    def test_an_asus_that_does_not_take_it(self):
        self.when("DEVS", [{"device_status": 0, "ReturnValue": True}])
        self.refused("err.nochange", battery._windows_set, 80)
        self.assertEqual(self.notes(), [])


class Printer(Case, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.windows(devices)
        self.swap(devices.core, "SYS32", TMP / "sys")
        self.spool = TMP / "sys/spool/PRINTERS"
        shutil.rmtree(self.spool, ignore_errors=True)
        self.spool.mkdir(parents=True)
        for n in ("00002.SPL", "00002.SHD", "00007.SPL"):
            (self.spool / n).touch()

    def test_a_name_with_spaces(self):
        devices.CURES["print_on"][1]({"name": "HP LaserJet (copy 1)"})
        self.assertIn("HP LaserJet (copy 1)", self.asked[-1])
        n = len(self.asked)
        devices.CURES["print_on"][1]({"name": "a\nb"})
        self.assertEqual(len(self.asked), n)

    def test_the_queue(self):
        self.when("Remove-CimInstance", (0, "left:\n"))
        devices.CURES["print_clear"][1]({})
        self.assertEqual((len(list(self.spool.iterdir())), len(self.asked)), (3, 1))
        self.when("Remove-CimInstance", (0, "left:2\n"))
        devices.CURES["print_clear"][1]({})
        self.assertEqual([f.name for f in self.spool.iterdir()], ["00007.SPL"])        # somebody has just sent that one
        self.assertIn("net start Spooler", self.asked)
        self.when("Remove-CimInstance", (1, "it does not answer"))
        os.utime(self.spool / "00007.SPL", (1, 1))
        devices.CURES["print_clear"][1]({})
        self.assertEqual(list(self.spool.iterdir()), [])

    def test_the_name_of_the_file_does_not_say_which_paper_it_is(self):
        for f in list(self.spool.iterdir()):
            f.unlink()
        for n, paper in (("FP00000", 2), ("FP00001", 3)):        # as they are in Windows Server 2022 and 2025
            (self.spool / f"{n}.SPL").write_bytes(b"a page")
            (self.spool / f"{n}.SHD").write_bytes(bytes.fromhex("23510000e000000085400008") + paper.to_bytes(4, "little") + bytes(1900))
        self.when("Remove-CimInstance", (0, "left:2\n"))
        devices.CURES["print_clear"][1]({})
        self.assertEqual(sorted(f.name for f in self.spool.iterdir()), ["FP00001.SHD", "FP00001.SPL"])

    def test_it_does_not_say_done_when_the_paper_comes_back(self):
        self.when("Remove-CimInstance", (0, "left:9\n"))
        self.when("K_J", (0, "left:9\n"))
        self.refused("err.nochange", devices.CURES["print_clear"][1], {})
        self.assertIn("net start Spooler", self.asked)


class Pieces(Case, unittest.TestCase):
    """What is installed for a program that does not open, and its way back."""

    def setUp(self):
        super().setUp()
        self.windows(missing)
        self.swap(remove, "VIEWS", (("HKLM", 1), ("HKLM", 2), ("HKCU", 1)))
        self.swap(missing, "_download", lambda _u, to: Path(to).touch())
        core.STATE.mkdir(parents=True, exist_ok=True)
        self.new = "HKLM" + remove.UNINSTALL + r"\{7DC387B8-E6A2-480C-8EF9-A6E51AE81C19}"
        self.old = "HKLM" + remove.UNINSTALL + r"\{57A73DF6-4BA9-4C1D-BBBB-517289FF6C13}"

    def vc(self, key, name="Microsoft Visual C++ 2015-2022 Redistributable (x64) - 14.44"):
        self.win.table[key] = {"DisplayName": name, "QuietUninstallString": r'"C:\ProgramData\Package Cache\x\VC_redist.x64.exe" /uninstall /quiet'}

    def install(self, code=0, does=lambda: None):
        def run(cmd, *_a, **_k):
            self.asked.append(" ".join(map(str, cmd)))
            if "setup.exe" in self.asked[-1]:
                does()
                return code, ""
            return 0, ""
        self.swap(missing, "run", run)
        missing._install(CTX, next(iter(missing.VC)) + ".x64")

    def test_a_new_one_can_go(self):
        self.install(does=lambda: self.vc(self.new))
        d = self.notes()[0]["data"]
        self.assertEqual(self.notes()[0]["kind"], "vc")
        missing._unvc(d)
        self.assertIn("VC_redist.x64.exe /uninstall /quiet", self.asked[-1])
        self.win.table.clear()        # Windows changed it for another
        n = len(self.asked)
        missing._unvc(d)
        self.assertEqual(len(self.asked), n)

    def test_one_that_took_the_place_of_another_stays(self):
        self.vc(self.old)
        self.install(does=lambda: (self.win.table.pop(self.old), self.vc(self.new)))
        self.assertEqual(self.notes(), [])

    def test_a_newer_one_was_there(self):
        self.install(5100)
        self.refused("err.failed", self.install, 1603)

    def test_net35_only_if_it_was_off(self):
        for state, n in (("Enabled", 0), ("Disabled", 1)):
            self.when("Get-WindowsOptionalFeature", (0, state))
            missing._install(CTX, "net35")
            self.assertEqual(len(self.notes()), n)


class Net(Case, unittest.TestCase):
    GUID = "{0A1B2C3D-0000-1111-2222-333344445555}"

    def setUp(self):
        super().setUp()
        self.windows(net)

    def test_the_card_is_known_by_the_name_that_does_not_change(self):
        self.when("Get-NetAdapter -InterfaceIndex", [{"g": self.GUID}])
        self.win.table[net.CARD.format("Tcpip", self.GUID)] = {"NameServer": "192.168.1.1,8.8.4.4"}
        self.assertTrue(net._set_dns({"dev": 7}, ("1.1.1.1", "1.0.0.1")))
        self.assertEqual(self.notes()[0]["data"], {"at": self.GUID, "old": ["192.168.1.1", "8.8.4.4"]})

    def test_a_no_is_a_no(self):
        self.when("Get-NetAdapter -InterfaceIndex", [{"g": self.GUID}])
        self.when("Set-DnsClientServerAddress", (1, "Access denied"))
        self.assertFalse(net._set_dns({"dev": 7}, ("1.1.1.1",)))

    def test_a_card_that_is_not_plugged_in(self):
        k = net.CARD.format("Tcpip", self.GUID)
        self.win.table[k] = {"NameServer": "1.1.1.1"}
        self.when("Set-DnsClientServerAddress", (7, ""))
        net._undns({"at": self.GUID, "old": ["192.168.1.1"]})
        self.assertEqual(self.win.get(k, "NameServer"), "192.168.1.1")
        self.when("Set-DnsClientServerAddress", (1, "no"))
        with self.assertRaises(OSError):
            net._undns({"at": self.GUID, "old": []})


class Disk(Case, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.windows(disks)

    def test_an_answer_that_is_not_one(self):
        self.when("Repair-Volume", (0, "NoErrorsFound\r\n"))
        self.assertEqual(disks.glance("C"), "NoErrorsFound")
        for answer in ((0, ""), (1, "NoErrorsFound"), (0, "Access denied")):
            self.when("Repair-Volume", answer)
            self.refused("err.failed", disks.glance, "C")

    def test_a_disk_nobody_knows_is_not_moved(self):
        d = {"failing": False, "sectors": 0, "state": "good", "ssd": False}
        for sure, ssd, flag in ((False, False, "/O"), (True, True, "/L"), (True, False, "/D")):
            self.swap(disks, "part", lambda _i, d={**d, "sure": sure, "ssd": ssd}: (d, {"id": "C", "label": "", "at": "C:\\", "fs": "NTFS"}))
            disks.tidy(CTX, {"part": "C"})
            self.assertEqual(self.asked[-1], f"defrag C: {flag} /U")


class Surface(Case, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.windows(disks)
        self.disk = {"id": "0", "name": "One", "ssd": False, "state": "ok", "failing": False, "sectors": 0, "parts": [], "size": 900 * disks.MB}

    def test_the_disk_that_says_it_is_about_to_fail(self):
        for health, state in ((0, "ok"), (1, "bad"), (2, "bad"), (5, "unknown"), (None, "unknown")):
            self.when("Get-PhysicalDisk", [{"Id": "0", "Name": "One", "Size": 10, "Kind": 3, "Bus": "SATA", "Health": health, "V": None}])
            self.assertEqual((health, disks.listing()[0]["state"]), (health, state))
        self.windows(repair)
        self.when("Get-PhysicalDisk", [{"Name": "One", "Health": 1}])
        self.assertTrue(repair.disks()[0]["bad"])

    def test_the_disk_that_is_dying_and_windows_calls_healthy(self):
        """Seen in Windows 11 and 10: the NVMe disk warns of it and Windows goes on saying 0, «healthy»."""
        page, asked, door = bytearray(512), [], [50]
        page[1:3], page[5], page[128:130] = (273 + 41).to_bytes(2, "little"), 7, (1234).to_bytes(2, "little")

        @contextlib.contextmanager
        def device(path):
            asked.append(path)
            yield lambda code, question, room: bytes(48) + bytes(page) if question[0] == door[0] else b""
        self.swap(self.win, "device", device)
        self.windows(disks, repair)
        self.when("Get-PhysicalDisk", [{"Id": "3", "Name": "One", "Size": 10, "Kind": 4, "Bus": "NVMe", "Health": 0, "Wear": None, "V": None}])
        for door[0], warns, state in ((50, 0, "ok"), (50, 2, "ok"), (50, 4, "bad"), (49, 1, "bad"), (49, 6, "bad")):       # 2 is only that it is hot
            page[0] = warns
            d = disks.listing()[0]
            self.assertEqual((warns, d["state"], d["temp"], d["wear"], d["hours"]), (warns, state, 41, 7, 1234))
            self.assertEqual((warns, repair.disks()[0]["bad"]), (warns, state == "bad"))
        self.assertEqual(set(asked), {r"\\.\PhysicalDrive3"})

        @contextlib.contextmanager
        def nobody(path):
            raise OSError(5, path)
            yield
        self.swap(self.win, "device", nobody)
        self.assertEqual(disks.listing()[0]["state"], "ok")      # it does not let itself be asked: what Windows says is left

    def reads(self, broken):
        tried = []

        class Raw:
            size = 900 * disks.MB

            def __init__(self, *_a):
                pass

            def read(self, pos, size=disks.MB):
                tried.append((pos, size))
                return None if broken(pos, size) else .001

            def close(self):
                pass
        self.swap(disks, "Raw", Raw)
        self.swap(disks, "find", lambda _i: dict(self.disk))
        self.swap(disks, "owners", lambda *_a: [])
        return disks.scan(types.SimpleNamespace(say=lambda k, **_a: tried.append(k), bar=lambda *_a: None, sink=lambda *_a: None, stop=threading.Event()), {"id": "0", "whole": True}), tried

    def test_a_disk_that_is_all_broken_is_let_go_of(self):
        out, tried = self.reads(lambda pos, _s: True)
        self.assertIn("dk.enough", tried)
        self.assertEqual((out["bad"], out["whole"], out["read"]), (256, False, 0))
        self.assertLess(len(tried), 330)      # 40 places, and the exact ones only of the first

    def test_one_broken_place(self):
        out, tried = self.reads(lambda pos, size: pos <= 700 * disks.MB + 8192 < pos + size)
        self.assertEqual((out["bad"], out["where"], out["whole"], out["read"]), (1, [700 * disks.MB + 8192], True, 899))
        self.assertNotIn("dk.enough", tried)

    def asks(self, *new):
        """Windows puts those lines in its list of the start."""
        def ask(script, _timeout=0, **a):
            self.win.put(disks.BOOT, "BootExecute", new[len(self.asked)], 7)
            self.asked.append(a)
            return [{"ReturnValue": 1}]
        self.swap(disks, "psj", ask)
        self.swap(disks, "part", lambda i: ({**self.disk}, {"id": i, "at": i + ":\\", "label": "", "fs": "NTFS"}))
        self.swap(disks, "boot_id", lambda: "1")
        self.win.winreg = types.SimpleNamespace(REG_MULTI_SZ=7)
        self.win.put(disks.BOOT, "BootExecute", ["autocheck autochk *"], 7)

    def test_asked_twice_and_taken_back(self):
        every, c, deep, d = "autocheck autochk *", r"autocheck autochk /p \??\C:", r"autocheck autochk /r \??\C:", r"autocheck autochk /p \??\D:"
        self.asks([c, every], [d, c, every], [d, deep, every])
        for part, whole in (("C", False), ("D", False), ("C", True)):
            self.assertEqual(disks.repair(CTX, {"part": part, "deep": whole}), {"boot": True})
        self.assertEqual((len(self.notes()), disks.pending()), (2, ["C", "D"]))
        self.assertEqual(disks.cancel(CTX, {}), {"undone": 2, "failed": []})
        self.assertEqual((self.win.get(disks.BOOT, "BootExecute"), self.notes(), disks.pending()), ([every], [], []))

    def test_the_one_that_takes_the_place_of_the_usual(self):
        self.asks([r"autocheck autochk /m \??\C:"])
        disks.repair(CTX, {"part": "C"})
        disks.cancel(CTX, {})
        self.assertEqual(self.win.get(disks.BOOT, "BootExecute"), ["autocheck autochk *"])

    def test_once_it_has_been_done_the_list_is_not_touched(self):
        self.asks([r"autocheck autochk /p \??\C:", "autocheck autochk *"])
        disks.repair(CTX, {"part": "C"})
        self.win.put(disks.BOOT, "BootExecute", ["autocheck autochk *", "another"], 7)
        disks.cancel(CTX, {})
        self.assertEqual(self.win.get(disks.BOOT, "BootExecute"), ["autocheck autochk *", "another"])

    def test_how_a_disk_is_after_the_start_is_asked_to_the_disk(self):
        """Windows 10 and 11 check it and leave no report of it (measured): Kernice said that it could not be finished."""
        core.save(core.STATE / "disk-boot.json", ["C", "S"])
        core.save(core.STATE / "disk-boot-at.json", {"t": 1, "boot": "1"})
        self.swap(disks, "boot_id", lambda: "2")
        looks, code = [], [0]
        self.swap(disks, "run", lambda cmd, *_a, **_k: looks.append(cmd) or (code[0], ""))
        self.win.put(disks.BOOT, "BootExecute", ["autocheck autochk *"], 7)
        self.assertEqual((disks.after_start()["how"], looks), ({"C": "done", "S": "done"}, []))       # nobody has looked: it is not said that it is well
        self.assertEqual([(j["part"], j["ok"], j["how"]) for j in offline.report()["jobs"]], [("C", False, "done"), ("S", False, "done")])
        for found, chkdsk, how in (("NoErrorsFound", 0, "well"), ("SpotFixNeeded", 0, "ill"), ("", 3, "ill"), ("", 0, "well")):        # the last two, of disks that are not NTFS
            code[0] = chkdsk
            self.when("Repair-Volume", (0, found) if found else (1, "not supported"))
            self.assertEqual((found, disks.after_start(look=True)["how"]), (found, {"C": how, "S": how}))
        self.assertEqual(looks, [["chkdsk", "C:"], ["chkdsk", "S:"]] * 2)
        self.win.put(disks.BOOT, "BootExecute", [r"autocheck autochk /p \??\S:", r"autocheck autochk /m \??\C:", "autocheck autochk *"], 7)       # somebody pressed a key
        self.assertEqual(disks.after_start(look=True)["how"], {"C": "well", "S": "undone"})
        disks.settle()
        self.assertEqual((disks.settled(), disks.after_start()["how"], offline.report()["jobs"][1]["how"]), (True, {"C": "well", "S": "undone"}, "undone"))


class Asleep(Case, unittest.TestCase):
    """Windows and macOS do not say which programs are stopped: Kernice writes it down, and any other Kernice can wake them."""

    def setUp(self):
        super().setUp()
        self.windows(memory)
        self.done = []
        self.win.session = lambda: 1
        self.win.suspend = lambda p, sleep: self.done.append((p, "stop" if sleep else "go")) or True
        self.win.efficient = lambda p, on=True: self.done.append((p, "last" if on else "normal")) or True
        self.win.trim = lambda p: None
        self.rows = [{"pid": 70, "ppid": 1, "uid": 1, "name": "chat.exe", "path": "", "mem": 90 << 20}, {"pid": 71, "ppid": 70, "uid": 1, "name": "chat.exe", "path": "", "mem": 9 << 20}]
        self.swap(memory, "processes", lambda: [dict(p) for p in self.rows])

    def seen(self):
        return {g["name"]: g["asleep"] for g in memory.apps()}

    def test_another_kernice_sees_it_and_wakes_it_up(self):
        name = memory.apps()[0]["name"]
        self.assertEqual((memory.sleep([name]), self.seen()), ([70, 71], {name: True}))
        self.assertEqual(memory.sleep([name]), [])          # it is asleep already
        self.assertEqual((memory.awake_all(), self.seen()), (1, {name: False}))
        self.assertEqual(self.done, [(70, "stop"), (71, "stop"), (70, "go"), (71, "go")])
        self.assertEqual(core.load(core.USER / memory.SLEPT, {"x": 1}), {})

    def test_what_was_left_last_in_line_goes_back_to_its_place(self):
        name = memory.apps()[0]["name"]
        self.assertEqual(memory.sleep([name], whole=False), [70, 71])
        memory.awake_all()
        self.assertEqual(self.done, [(70, "last"), (71, "last"), (70, "normal"), (71, "normal")])

    def test_a_number_that_belongs_to_another_program_now(self):
        memory.sleep([memory.apps()[0]["name"]])
        self.rows = [{"pid": 70, "ppid": 1, "uid": 1, "name": "paint.exe", "path": "", "mem": 90 << 20}]
        self.assertEqual(list(self.seen().values()), [False])

    def test_a_small_one_can_be_woken_up_too(self):
        self.rows = [dict(self.rows[0], mem=1 << 20)]
        name = memory.apps(None, 0)[0]["name"]
        memory.sleep([name])
        self.assertEqual(self.seen(), {name: True})

    def test_freeing_memory_leaves_nobody_slow(self):
        trimmed = []
        self.win.privilege = self.win.memory_list = lambda *_a: None
        self.win.trim = trimmed.append
        self.win.processes = lambda: [(70, 1, "chat.exe", "", 90 << 20, 1)]
        memory.squeeze_windows(core.Ctx(lambda e: None))
        self.assertEqual((trimmed, self.done), ([70], []))

    def test_the_same_on_a_mac(self):
        sent = []
        for name, value in (("WIN", False), ("MAC", True), ("who", lambda: (1, 1, ""))):
            self.swap(memory, name, value)
        for n, name in enumerate(("SIGSTOP", "SIGCONT")):
            if not hasattr(memory.signal, name):       # Windows does not have them
                setattr(memory.signal, name, 100 + n)
                self.addCleanup(delattr, memory.signal, name)
        self.swap(memory.os, "kill", lambda p, s: sent.append((p, s)))
        name = memory.apps()[0]["name"]
        memory.sleep([name])
        self.assertEqual(self.seen(), {name: True})
        memory.awake_all()
        self.assertEqual((self.seen(), [s for _p, s in sent]), ({name: False}, [memory.signal.SIGSTOP] * 2 + [memory.signal.SIGCONT] * 2))


class Repair(Case, unittest.TestCase):
    def test_the_tools_of_who_has_the_desktop(self):
        self.swap(core, "WIN", True)
        self.swap(core, "LINUX", False)
        self.swap(core, "is_admin", lambda: True)
        self.swap(core, "lock", lambda *_a: contextlib.nullcontext())      # it is of the real Windows
        spec = importlib.util.spec_from_file_location("repair_there", repair.__file__)      # the repairs are chosen when it is read
        there = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(there)
        k = rf"HKU\{self.win.sid}\Software\Microsoft\Windows\CurrentVersion\Policies\System"
        self.win.table[k] = {"DisableTaskMgr": 1}
        there.REPAIRS["tools"]["do"](CTX)
        self.assertEqual((there.REPAIRS["tools"]["side"], self.win.get(k, "DisableTaskMgr")), ("root", 0))
        self.win.sid = None
        self.refused("err.failed", there.REPAIRS["tools"]["do"], CTX)

    def test_a_folder_whose_service_comes_back_by_itself(self):
        folder, asked, waits = Path(tempfile.mkdtemp(dir=TMP)) / "catroot2", [], []
        (folder / "x").mkdir(parents=True)
        self.swap(repair, "run", lambda cmd, *_a: (asked.append(cmd[2]), (0, ""))[1])
        self.swap(repair.time, "sleep", lambda _s: None)
        self.win.running = lambda _s: len(asked) < 3       # twice it is there again before the folder can be moved
        self.win.next_start = lambda a, b: waits.append((a, b)) or True
        real = Path.rename
        with mock.patch.object(Path, "rename", lambda a, b: real(a, b) if len(asked) > 2 else (_ for _ in ()).throw(PermissionError(13, "in use"))):
            self.assertFalse(repair._anew(folder, ["cryptsvc"]))
        self.assertEqual((asked, folder.exists(), (folder.parent / "catroot2.kernice/x").is_dir(), waits), (["cryptsvc"] * 3, False, True, []))
        folder.mkdir()
        with mock.patch.object(Path, "rename", mock.Mock(side_effect=PermissionError(13, "in use"))):
            self.assertTrue(repair._anew(folder, ["cryptsvc"], -1))
        self.assertEqual(waits, [(folder, folder.parent / "catroot2.kernice")])

    def test_what_was_to_go_at_the_next_start_and_not_any_more(self):
        """The newest Windows writes «*1» before each name."""
        self.swap(stuck, "WIN", True)
        self.win.winreg, self.win.drop = types.SimpleNamespace(REG_MULTI_SZ=7), lambda p, n: self.win.table[p].pop(n)
        name, mine, other = "PendingFileRenameOperations", r"C:\Users\Ana\a [1].txt", ["\\??\\C:\\old.tmp", ""]
        for mark in ("\\??\\", "*1\\??\\"):
            self.win.table[stuck.PENDING] = {name: [*other, mark + mine, mark + r"C:\Kernice.bin\1"]}
            self.assertTrue(stuck._waits(mine.upper()))
            stuck._forget({"path": mine})
            self.assertEqual((self.win.get(stuck.PENDING, name), stuck._waits(mine)), (other, False))
            self.win.table[stuck.PENDING] = {name: [mark + mine, mark + r"C:\Kernice.bin\1"]}
            stuck._forget({"path": mine})
            self.assertEqual(self.win.table[stuck.PENDING], {})

    def test_called_off_it_stays_where_it_was(self):
        self.swap(stuck, "WIN", True)
        self.swap(offline, "WIN", True)
        self.swap(core, "is_admin", lambda: True)
        self.swap(offline, "forget", lambda: None)
        self.win.winreg, self.win.drop, self.win.owner = types.SimpleNamespace(REG_MULTI_SZ=7), lambda p, n: self.win.table[p].pop(n), lambda _p: None
        kept = core.STATE / "Kept.txt"
        core.STATE.mkdir(parents=True, exist_ok=True)
        kept.write_text("x")
        core.journal().add("sk.took", "stuck", {"at": str(kept), "path": str(kept), "to": str(core.STATE / "bin/1")}, "stuck")
        name = "PendingFileRenameOperations"
        self.win.table[stuck.PENDING] = {name: ["*1\\??\\C:\\old.tmp", "", f"*1\\??\\{kept}", "*1\\??\\C:\\Kernice.bin\\1"]}
        self.assertEqual(offline.waits(), [{"name": "stuck"}])
        offline.cancel(CTX, {})
        self.assertEqual((offline.waits(), self.notes(), kept.read_text(), self.win.table[stuck.PENDING]), ([], [], "x", {name: ["*1\\??\\C:\\old.tmp", ""]}))


class Others(Case, unittest.TestCase):
    def test_the_same_windows_with_another_number(self):
        iso, pc = {"arch": "x64", "langs": ["es-ES"], "editions": ["Core"], "build": 26100}, {"arch": "x64", "lang": "es-es", "edition": "Core", "called": "Home", "build": 26200}
        self.assertIsNone(renew.fits(iso, pc))
        self.assertIsNone(renew.fits({**iso, "build": 19041}, {**pc, "build": 19045}))
        self.assertEqual(renew.fits({**iso, "build": 22621}, pc)[0], "old")

    def test_a_driver_that_fails_halfway_is_written_down(self):
        self.windows(drivers)
        self.win.restore_point = lambda: None
        rows = [{"oem1.inf": "a"}] * 2 + [{"oem1.inf": "a", "oem2.inf": "b"}]
        self.swap(drivers, "_infs", lambda: rows.pop(0) if len(rows) > 1 else rows[0])
        self.swap(drivers, "_codes", dict)
        self.swap(drivers, "_from_catalog", mock.Mock(side_effect=OSError("the second of two")))
        self.swap(drivers.time, "sleep", lambda _s: None)
        core.STATE.mkdir(parents=True, exist_ok=True)
        with contextlib.suppress(core.Refused):
            out = drivers._install_windows(CTX, [{"from": "catalog", "id": "0a1b2c3d-0000-1111-2222-333344445555|PCI\\VEN_1", "name": "x"}])
            self.assertEqual(out["done"], [])
        self.assertEqual(self.notes()[0]["data"]["new"], {"oem2.inf": "b"})

    def test_a_piece_that_is_left_with_no_driver(self):
        """Taking its driver out leaves it with none, and Windows says that all is well: it is found anew, and the list tells it is missing."""
        self.windows(drivers)
        net, chip, disk = "PCI\\VEN_1&DEV_1\\1", "PCI\\VEN_1&DEV_2\\2", "PCI\\VEN_1&DEV_3\\3"
        row = lambda x, inf: {"DeviceID": x, "InfName": inf, "DriverVersion": "1"}      # noqa: E731
        self.swap(drivers, "_infs", lambda: {"oem1.inf": "a", "oem2.inf": "not the same any more"})
        key = "HKLM\\SYSTEM\\CurrentControlSet\\Enum\\"
        rows = [row(net, "oem1.inf"), row(chip, "OEM1.inf"), row(disk, "oem2.inf")]       # and Windows still says them after the driver is gone
        self.swap(drivers, "psj", lambda *_a: rows)
        for left, taken in (({"HardwareID": [net]}, [net]), ({}, [])):       # chip: another one takes its place. Nothing at all is an answer that never came
            did = []
            self.win.table = {key + net: left, key + chip: {"HardwareID": [chip], "Driver": "{4d36e97d}\\0001"}}
            self.swap(drivers, "run", lambda order, *_a, did=did, **_k: (did.append(order[1:]), (0, ""))[1])
            drivers._driver_back({"at": "oem1.inf", "new": {"oem1.inf": "a", "oem2.inf": "b"}})
            self.assertEqual(did, [["/delete-driver", "oem1.inf", "/uninstall", "/force"], *(["/remove-device", x] for x in taken), ["/scan-devices"]])
        found = [{"DeviceID": x, "Name": "?", "PNPClass": None, "Service": service, "Code": 0, "Ids": [x], "More": None} for x, service in ((net, None), (chip, None), (disk, "stornvme"), ("SWD\\A\\1", None))]
        self.win.table[key + net] = {"HardwareID": [net]}
        self.swap(drivers, "psj", lambda what, *_a: {drivers.DEVICES: found, drivers.INSTALLED: rows, drivers.OFFERED: []}[what])
        self.swap(drivers, "find_old", lambda _ids: None)
        self.assertEqual([(r["id"], r["driver"]) for r in drivers._windows(CTX) if r["state"] == "missing"], [(net, None)])

    def test_the_date_of_a_laptop_that_slept(self):
        self.windows(clock)
        for jumps, says in (([9 * 86400] * 6, []), ([400 * 86400], []), ([400 * 86400] * 2, ["ck.jumps"])):
            self.when("Kernel-General", [{"D": x} for x in jumps])
            self.assertEqual(clock.dead(), says)

    def test_what_the_board_said_when_windows_started(self):
        """Windows 11 writes the hour of the board, in that of the place; Windows 10, only that it went on from the last one it had seen."""
        self.windows(clock)
        year = 978307203      # the 1st of January of 2001, as in the clouds
        zone = time.localtime().tm_gmtoff
        for said, want, signs in (([{"R": 9, "B": year, "F": True}], year - zone + 60, ["ck.year"]), ([{"R": 9, "B": None, "F": True}], 61, []), ([{"R": 9, "B": None, "F": False}], None, []),
                                  ([{"R": 9, "B": 1798610056, "F": False}], 1798610056 - zone + 60, []), ([], None, [])):
            self.when("Id=238", said)
            self.when("Id=1;", [])
            self.assertEqual((clock.board(60), clock.dead()), (want, signs))
            note = {}
            self.assertEqual((clock.board(60, note), clock.board(60, note)), (want, None))      # each start is looked at once
            self.assertEqual(note, {"start": 9} if said else {})

    def test_linux_inside_windows_is_not_what_is_left_over(self):
        self.assertTrue(debloat.NEVER.search("MicrosoftCorporationII.WindowsSubsystemForLinux"))

    def test_what_cannot_be_looked_at_is_not_gone(self):
        for e, says in ((PermissionError(), False), (OSError(22, "?"), False)):
            with mock.patch.object(orphans.os, "lstat", side_effect=e):
                self.assertEqual(orphans.gone("/opt/some/thing"), says)
        self.assertTrue(orphans.gone(TMP / "kernice-that-is-not" / "here"))

    def test_an_entry_of_a_program_that_is_not_there(self):
        """The list of what is left over is made whole: it once broke with the first one it found."""
        self.windows(orphans)
        self.swap(orphans.remove, "apps", lambda *_a: [])
        h = "HKLM"
        self.swap(orphans.remove, "VIEWS", ((h, 0),))
        dead, k = r"Z:\Zorb\zorb.exe", f"{h}{orphans.remove.UNINSTALL}\\Zorb"
        self.win.table = {k: {"DisplayName": "Zorb", "UninstallString": f'"{dead}" /u'}, rf"{h}\SOFTWARE\Microsoft\Windows\CurrentVersion\Run": {"Zorb": dead}}
        self.swap(orphans, "_file_in", lambda c: dead if "Zorb" in str(c) else "")
        self.swap(orphans, "gone", lambda f: str(f).startswith("Z:"))
        rows = orphans._windows("root")
        self.assertLessEqual({"entry", "value"}, {r["id"].split("|")[1] for r in rows})

    def test_how_a_program_says_it_is_taken_away(self):
        """An order that is only a name is one of Windows: saying that it is not there offers to sweep a program that still is."""
        there = {r"C:\Zorb Two\unins.exe", r"C:\W\System32\msiexec.exe"}
        self.swap(remove.os.path, "isfile", lambda f: f in there)
        self.swap(remove, "tool", lambda n: next((f"C:\\W\\System32\\{x}.exe" for x in ("rundll32", "msiexec") if n.lower() in (x, x + ".exe")), None))
        for cmd, want in ((r'"C:\Zorb Two\unins.exe" /S', (r"C:\Zorb Two\unins.exe", "/S")), (r"C:\Zorb Two\unins.exe /S /D=C:\a b", (r"C:\Zorb Two\unins.exe", r"/S /D=C:\a b")),
                          (r"C:\Zorb Two\unins.exe", (r"C:\Zorb Two\unins.exe", "")), (r'"C:\Gone\unins.exe" /S', ("", "")), (r"C:\Gone\unins.exe", ("", "")), ("", ("", "")),
                          ("unins.exe /S", ("", "")), ("MsiExec.exe /I{AB-1}", (r"C:\W\System32\msiexec.exe", "/X{AB-1}")), ("msiexec /x {AB-1}", (r"C:\W\System32\msiexec.exe", "/x {AB-1}")),
                          (r"C:\W\System32\msiexec.exe /i {AB-1}", (r"C:\W\System32\msiexec.exe", "/X {AB-1}")),
                          (r'RunDll32 C:\Old\Ctor.dll,LaunchSetup "C:\Old\setup.exe" -uninst', (r"C:\W\System32\rundll32.exe", r'C:\Old\Ctor.dll,LaunchSetup "C:\Old\setup.exe" -uninst')),
                          ("rundll32.exe dfshim.dll,ShArpMaintain Zorb.application", (r"C:\W\System32\rundll32.exe", "dfshim.dll,ShArpMaintain Zorb.application"))):
            self.assertEqual(remove.uninstaller(cmd), want, cmd)

    def test_what_many_programs_share_is_never_of_one(self):
        """A program called like a drawer of Windows, one that lives inside the folder of another, and the drivers."""
        self.windows(remove)
        soft, run, serv = r"HKLM\SOFTWARE", r"HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Run", self.win.SERVICES
        zorb = r"C:\Program Files\Zorb"
        self.swap(remove, "WINDIR", r"C:\Windows")
        self.win.table = {rf"{soft}\Classes": {"x": 1}, rf"{soft}\Zorb": {"x": 1}, run: {"Zorb": zorb + r"\zorb.exe", "Other": zorb + r"\Other\other.exe"},
                          rf"{serv}\zorb": {"ImagePath": f'"{zorb}\\zorb.exe" -s', "Type": 16}, rf"{serv}\zorbdrv": {"ImagePath": rf"\??\{zorb}\zorb.sys", "Type": 1}}
        with mock.patch.object(remove, "os", mock.Mock(wraps=os, path=ntpath, sep="\\", environ=os.environ)), mock.patch.object(remove, "may_take", lambda *_a: True):
            got = {(x["kind"], x.get("name", x["at"])) for x in remove._registry({"dir": zorb, "id": "x:zorb"}, {"zorb", "classes"}, "", [ntpath.normcase(zorb + r"\Other")])}
        self.assertEqual(got, {("key", rf"{soft}\Zorb"), ("value", "Zorb"), ("service", "zorb")})
        self.assertEqual([remove.norm(remove.KEY.match(k)[1]) in remove.LOCKED for k in (rf"{soft}\Classes\exefile", rf"{soft}\WOW6432Node\Microsoft\x", rf"{soft}\Zorb")], [True, True, False])

    def test_only_a_program_and_not_a_driver(self):
        self.windows(remove)
        self.swap(remove, "WINDIR", r"C:\Windows")
        for image, kind, yes in ((r"C:\Zorb\z.exe -x", 16, True), (r'"C:\Zorb\z.exe"', 288, True), (r"C:\Zorb\z.sys", 1, False), (r"\??\C:\Zorb\z.sys", 1, False), (r"System32\drivers\z.sys", 16, False),
                                 (r"C:\Windows\System32\svchost.exe -k x", 32, False), ("", 16, False), (r"C:\Zorb\z.exe", None, False)):
            self.win.table = {rf"{self.win.SERVICES}\zorb": {"ImagePath": image, "Type": kind}}
            with mock.patch.object(remove.os.path, "normcase", ntpath.normcase):
                self.assertEqual(remove._spare("zorb"), yes, image)

    def test_the_folders_a_program_lives_in(self):
        self.swap(remove, "WIN", True)
        self.swap(remove, "uninstaller", lambda c: (c, ""))
        a = {"dir": "", "cmd": r"C:\Zorb\unins.exe", "icon": r'"C:\Zorb Two\zorb.exe",-3'}
        self.assertEqual(remove._homes(a), ["", r"C:\Zorb", r"C:\Zorb Two"])
        self.assertEqual(remove._homes({"dir": "x", "cmd": r"C:\unins.exe", "icon": None}), ["x"])       # a whole disk is not the home of anybody

    def test_the_report_of_the_start_is_seen_once(self):
        core.save(offline.REPORT, {"t": 1796500000, "took": 3, "jobs": []})
        self.swap(offline, "WIN", False)
        self.swap(core, "USER", TMP / "state" / "user")
        self.assertIsNotNone(offline.report())
        offline._seen(CTX, {})
        self.assertIsNone(offline.report())


class Zone(Case, unittest.TestCase):
    """The safe zone: what it takes in and when it is emptied."""

    def setUp(self):
        super().setUp()
        self.swap(box, "BOXES", TMP / "box")
        shutil.rmtree(TMP / "box", ignore_errors=True)
        self.one = TMP / "box" / ("a" * 12)
        (self.one / "home").mkdir(parents=True)

    @unittest.skipUnless(hasattr(os, "mkfifo"), "no pipes here")
    def test_a_pipe_is_not_a_file(self):
        p = TMP / "pipe"
        os.mkfifo(p)
        self.refused("err.nofile", box._path, {"path": str(p)})

    @unittest.skipIf(core.WIN, "there it is asked in another way")
    def test_the_box_of_another_window_stays(self):
        core.save(self.one / "by", "1")
        box.empty()
        self.assertTrue(self.one.exists())
        core.save(self.one / "by", str(os.getpid()))
        box.empty()
        self.assertFalse(self.one.exists())

    def test_the_machine_of_windows_is_open(self):
        (self.one / "box.wsb").touch()
        self.swap(box, "run", self.run_)
        self.when("tasklist", (0, '"WindowsSandboxRemoteSession.exe","4242"'))
        box.empty()
        self.assertTrue(self.one.exists())
        self.when("tasklist", (0, '"explorer.exe","42"'))
        box.empty()
        self.assertFalse(self.one.exists())

    def test_it_does_not_offer_what_it_would_refuse(self):
        f = TMP / "x.bin"
        f.write_bytes(b"\0\1\2\3" * 8)
        self.swap(box, "wall", lambda: {"on": True, "how": "own", "strong": 2, "need": ""})
        self.swap(box, "_command", lambda *_a: None)
        self.assertFalse(box.look(CTX, {"path": str(f)})["can"])


@unittest.skipUnless(sys.platform == "linux", "only there")
class Caller(unittest.TestCase):
    """Who opens the window has to be the same person."""

    def test_the_owner_of_the_call(self):
        with socket.create_server(("127.0.0.1", 0)) as s, socket.create_connection(s.getsockname()) as c:
            s.accept()[0].close()
            theirs, ours = c.getsockname()[1], s.getsockname()[1]
            self.assertFalse(server._stranger(theirs, ours))
            with mock.patch.object(server.os, "getuid", lambda: os.stat("/proc/self").st_uid + 7):
                self.assertEqual(server._stranger(theirs, ours), os.stat("/proc/self").st_uid != 0)
            self.assertFalse(server._stranger(1, ours))


if __name__ == "__main__":
    unittest.main()
